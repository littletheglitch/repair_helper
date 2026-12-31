// The circuit library's group files, one per line, in the order the page lists them. Adding a group is one
// line here plus its file <group>.js (see README.md). The page loads each /tools/circuit-library/<g>.js;
// the tests require them all through CircuitLibrary.loadAll().
(function (root) {
'use strict';
const GROUPS = [
  'basics',
  'led',
  'transistor',
  'opamp',
  'timers-555',
  'filters',
  'oscillators',
  'power',
  'audio',
  'interfacing',
  'sensors',
];
if (typeof module !== 'undefined' && module.exports) module.exports = GROUPS;
else root.CircuitLibraryGroups = GROUPS;
})(typeof self !== 'undefined' ? self : this);
