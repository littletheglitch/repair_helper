// Bootstrap: register the .ts resolver, then run the DEADBOARD spice CLI.
import { register } from 'node:module';
import { pathToFileURL } from 'node:url';
register('/home/z/my-project/scripts/dbresolve.mjs', pathToFileURL('/home/z/my-project/scripts/'));
process.argv = ['node', 'spice-cli', ...process.argv.slice(2)];
await import('/home/z/my-project/eds_work/deadboard_src/deadboard-main/src/spice/cli.ts');
