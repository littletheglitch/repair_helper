"""Regression coverage for the v1.1.5 repair patch."""
import shutil
import subprocess

import pytest

from eda import conversation, database, documents, edu, pdfstudy
from eda.tools import repair_scenario
from eda.cli import dispatch


def test_measurements_keep_mode_and_sign():
    # v1.1.15 (round-10): Persian is refused by design; the English
    # twin of the old mixed sentence keeps the same expectations.
    readings = conversation.parse_measurements(
        'VIN 19V, +5V 0V, resistance to ground 3V3 4 ohm; diode 3V3 0.42V')
    assert [(r['kind'], r['value']) for r in readings] == [
        ('voltage', 19), ('voltage', 0), ('resistance', 4), ('diode', .42)]


def _attach(tmp_path, text):
    path = tmp_path / 'reference.cir'
    path.write_text(text, encoding='utf-8')
    dispatch('case new reference')
    assert 'attached' in dispatch(f'case netlist "{path}"').lower()


def test_case_passive_comparison_and_signed_current(tmp_app, tmp_path):
    _attach(tmp_path, 'Passive rail\nR1 OUT 0 100\n.end\n')
    assert '──[R1]──' in dispatch('where R1')
    assert '100 Ω' in dispatch('rail check OUT 100ohm')
    assert 'SPICE' in dispatch('rail inject OUT 1')
    out = dispatch('rail check OUT -10mA')
    assert 'direction mismatch' in out and 'matches' not in out
    assert 'matches' in dispatch('rail check OUT 10mA')


def test_seeded_fault_is_replayable(tmp_app, tmp_path):
    path = tmp_path / 'divider.cir'
    path.write_text('Divider\nV1 IN 0 10\nR1 IN OUT 100\nR2 OUT 0 100\n.op\n.end\n')
    try:
        for _ in range(2):
            assert 'loaded' in repair_scenario.load(str(path))
            out = repair_scenario.random_fault('1 --seed same-round')
            assert repair_scenario._SESSION['injected'], out
            if _ == 0:
                first = repair_scenario._SESSION['injected'].copy()
            else:
                assert repair_scenario._SESSION['injected'] == first
    finally:
        repair_scenario._reset()


def test_diode_comparison_uses_probe_direction(tmp_app, tmp_path):
    _attach(tmp_path, 'Single diode\nD1 OUT 0 DM\n.model DM D(Is=1e-15 N=1)\n.end\n')
    assert 'needs probe direction' in dispatch('rail check OUT 0.7 diode')
    forward = dispatch('rail check OUT 0.7 diode rail-positive 1mA')
    reverse = dispatch('rail check OUT 0.7 diode ground-positive 1mA')
    assert 'passive deck reference:' in forward and '1 mA' in forward
    assert 'open path' in reverse and 'passive deck reference:' not in reverse


def test_case_signal_with_and_without_injection(tmp_app, tmp_path):
    _attach(tmp_path, 'Transient deck\nV1 IN 0 SIN(0 1 1000)\nR1 IN OUT 100\n'
             'R2 OUT 0 100\n.tran 10u 4m\n.end\n')
    baseline = dispatch('rail signal OUT 1 1000')
    assert 'base model' in baseline and 'close' in baseline
    dispatch('rail inject OUT 0.5')
    injected = dispatch('rail signal OUT 0.002 1000 OUT')
    assert 'injection at OUT' in injected


def _quiz():
    row = database.execute("INSERT INTO quiz_sets(title,page_lo,page_hi,n_questions,generator,created_at) "
                           "VALUES('test',1,1,2,'pdfstudy-v1',?)",
                           (database.now_iso(),))
    for i in range(2):
        database.execute('INSERT INTO quiz_questions(set_id,idx,kind,stem,options_json,correct_idx,source_page) '
                         'VALUES(?,?,?,?,?,?,?)', (row.lastrowid, i, 'recall', 'question', '["A","B","C","D"]', 0, 1))
    return row.lastrowid


def test_pdf_resume_and_selective_stop(tmp_app):
    a, b = _quiz(), _quiz()
    dispatch(f'pdfquiz start {a} --keep')
    dispatch(f'pdfquiz start {b} --keep')
    assert 'Several quiz' in dispatch('pdfquiz answer 1')
    assert 'Q2.' in dispatch(f'pdfquiz answer 1 {a}')
    assert 'Q2.' in dispatch(f'pdfquiz resume {a}')
    dispatch(f'pdfquiz stop {b}')
    assert 'FINISHED' in dispatch(f'pdfquiz answer 1 {a}')
    edu.place_start()
    placement = database.query_one("SELECT id FROM quiz_sets WHERE generator='edu-placement'")['id']
    assert 'placement quiz' in pdfstudy.start(placement)
    assert database.query_one('SELECT cursor FROM quiz_state WHERE set_id=?', (placement,))['cursor'] == 0


def test_task_list_and_lab(tmp_app):
    dispatch('task add check regulator --case 7 --prio high')
    dispatch('task add check fuse --case 8 --prio high')
    dispatch('task add check connector --case 7 --prio low')
    rows = dispatch('task list open --case 7 --prio high')
    assert 'check regulator' in rows
    assert 'check fuse' not in rows and 'check connector' not in rows
    assert 'uncertainty' in edu.lesson_start('lab_uncertainty').lower()


def test_import_ocr_keeps_physical_pages(tmp_app, monkeypatch):
    engine = shutil.which('tesseract')
    if not engine or 'eng' not in subprocess.check_output([engine, '--list-langs'], text=True).splitlines():
        pytest.skip('Tesseract with English data required')
    fitz = pytest.importorskip('fitz')
    path = tmp_app / 'mixed.pdf'
    with fitz.open() as source, fitz.open() as mixed:
        page = source.new_page(width=500, height=130)
        page.insert_text((20, 52), 'The input voltage is 19 V.', fontsize=26)
        mixed.new_page(width=500, height=130).insert_text((20, 52), 'Selectable text on the first page.')
        mixed.new_page(width=500, height=130).insert_image(page.rect, pixmap=page.get_pixmap(matrix=fitz.Matrix(2, 2)))
        mixed.new_page(width=500, height=130)
        mixed.save(path)
    original = documents.config.load_settings
    monkeypatch.setattr(documents.config, 'load_settings', lambda: {
        **original(), 'documents': {'ocr_enabled': True, 'ocr_language': 'eng', 'ocr_max_pages': 2}})
    imported = documents.import_file(path)
    assert imported.meta['ocr_pages'] == [2]
    assert imported.meta['pages_without_text'] == [3]
    pages = pdfstudy.page_texts(imported.doc_id, 2, 3)
    assert [p for p, _ in pages] == [2]
    assert '19 V' in pages[0][1]
    notes = dispatch(f'pdf notes {imported.doc_id} --pages 2-3')
    assert 'Coverage warning: 1' in notes and 'OCR used on p2' in notes
    quiz = dispatch(f'pdfquiz make {imported.doc_id} --pages 2-2 -n 10')
    assert 'Quiz set #' in quiz and 'OCR text in this range' in quiz
    assert 'requested 10' in quiz
    assert 'Cannot build quiz: no extracted text' in dispatch(f'pdfquiz make {imported.doc_id} --pages 3-3')
    assert 'ascending order' in dispatch(f'pdfquiz make {imported.doc_id} --pages 3-2')
