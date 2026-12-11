"""Shell regression runner tests; no device or real subprocess CLI work."""
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

SCRIPT=Path(__file__).resolve().parents[1]/'scripts'/'first-regression.sh'


@unittest.skipUnless(os.name=='posix' and shutil.which('bash'),'POSIX bash required')
class FirstRegressionTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        (self.root/'VERSION').write_text('test\n')
        (self.root/'airreps').mkdir()
        (self.root/'reference').mkdir()
        (self.root/'reference'/'manifest.json').write_text('{}')
        (self.root/'backup').mkdir()
        self.calls=self.root/'calls'
        self.fake=self.root/'fake-python'
        self.fake.write_text("""#!/bin/sh
printf '%s\\n' "$*" >> "$CALLS"
printf 'mock stdout\\n'
printf 'mock stderr\\n' >&2
case "$*" in
    *"$FAIL_STEP"*) if [ -n "$FAIL_STEP" ]; then exit 7; fi;;
esac
exit 0
""")
        self.fake.chmod(0o700)

    def invoke(self,*args,fail=''):
        return subprocess.run(['bash',str(SCRIPT),*args],cwd=self.root,
                              env=dict(os.environ,PYTHON=str(self.fake),CALLS=str(self.calls),FAIL_STEP=fail),
                              capture_output=True,text=True,timeout=15)

    def test_sequential_phases_and_logs(self):
        self.assertEqual(self.invoke('offline','run').returncode,0)
        self.assertEqual(self.invoke('hardware','run','test-device','reference','backup').returncode,0)
        files=['BullSuper.apk','original.zip','left with space.bin','right.bin']
        for name in files:
            (self.root/name).touch()
        self.assertEqual(self.invoke('qualify','run',*files).returncode,0)
        run=self.root/'run'
        for stage,label in [('offline','self-test'),('hardware','bundle'),('qualify','qualification')]:
            self.assertTrue((run/stage/'ok').is_file())
            self.assertEqual((run/stage/(label+'.stdout')).read_text(),'mock stdout\n')
            self.assertEqual((run/stage/(label+'.stderr')).read_text(),'mock stderr\n')
        calls=self.calls.read_text().splitlines()
        self.assertEqual(len(calls),7)
        self.assertIn('backup --check-only',calls[3])
        self.assertIn('--reconnects 0 --connect-attempts 2',calls[3])
        self.assertIn('--connect-attempts 2',calls[4])
        self.assertIn('--cycles 3',calls[4])
        self.assertIn('--bundle run/hardware/diagnostics',calls[6])
        self.assertNotEqual(self.invoke('hardware','run','test-device','reference','backup').returncode,0)
        self.assertEqual(self.calls.read_text().splitlines(),calls)

    def test_failure_stops_and_preserves_both_streams(self):
        self.assertEqual(self.invoke('offline','run').returncode,0)
        r=self.invoke('hardware','run','test-device','reference','backup',fail='backup --check-only')
        self.assertEqual(r.returncode,7)
        self.assertIn('mock stderr',r.stderr)
        self.assertNotIn('mock stdout',r.stdout)
        stage=self.root/'run'/'hardware'
        self.assertTrue((stage/'binding.stdout').is_file())
        self.assertTrue((stage/'binding.stderr').is_file())
        self.assertFalse((stage/'bundle.stdout').exists())
        self.assertFalse((stage/'ok').exists())
        self.assertNotEqual(self.invoke('qualify','run','a','b','c','d').returncode,0)
        self.assertEqual(len(self.calls.read_text().splitlines()),4)

    def test_offline_failure_and_missing_apk(self):
        self.assertNotEqual(self.invoke('offline','missing','no.apk').returncode,0)
        self.assertFalse((self.root/'missing').exists())
        r=self.invoke('offline','run',fail='unittest discover')
        self.assertEqual(r.returncode,7)
        self.assertFalse((self.root/'run'/'offline'/'ok').exists())
        self.assertNotEqual(self.invoke('hardware','run','test-device','reference','backup').returncode,0)
        self.assertEqual(len(self.calls.read_text().splitlines()),2)

    def test_optional_apk_path_is_checked(self):
        (self.root/'Bull Super.apk').touch()
        self.assertEqual(self.invoke('offline','run','Bull Super.apk').returncode,0)
        self.assertIn('--source-only Bull Super.apk',self.calls.read_text())

    def test_verbose_is_opt_in_and_stderr_visible(self):
        r=self.invoke('--verbose','offline','run')
        self.assertEqual(r.returncode,0)
        self.assertIn('mock stderr',r.stderr)
        self.assertIn('unittest discover -s tests -v',self.calls.read_text())
        r=self.invoke('--verbose','hardware','run','test-device','reference','backup')
        self.assertEqual(r.returncode,0)
        self.assertIn('Keep both earbuds in the open',r.stdout)
        self.assertIn('mock stderr',r.stderr)
        calls=self.calls.read_text().splitlines()
        self.assertTrue(calls[3].endswith('--verbose'))
        self.assertTrue(calls[4].endswith('--verbose'))
        self.assertNotIn('--verbose',calls[5])
