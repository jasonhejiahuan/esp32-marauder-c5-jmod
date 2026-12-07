import contextlib,io,json,unittest
from unittest.mock import patch
from marauder_cli import main

class CliTests(unittest.TestCase):
    def test_stop_does_not_report_success_for_unconfirmed_member(self):
        state=dict(enabled=True,wanted=False,phase='idle',devices=[dict(device_id='a',selected=True,ready=False,actual=None,error=None)])
        class Opener:
            def open(self,request,timeout):
                payload={'token':'test'} if request.full_url.endswith('/session') else {'array':state} if request.full_url.endswith('/console') else state
                return io.BytesIO(json.dumps(payload).encode())
        errors=io.StringIO()
        with patch('marauder_cli.urllib.request.build_opener',return_value=Opener()),contextlib.redirect_stderr(errors):
            self.assertEqual(main(['stopscan']),1)
        self.assertIn('未确认停止',errors.getvalue())

    def test_help_does_not_require_running_service(self):
        output=io.StringIO()
        with patch('marauder_cli.urllib.request.build_opener') as opener,contextlib.redirect_stdout(output):
            self.assertEqual(main(['array','help']),0)
            opener.return_value.open.assert_not_called()
        self.assertIn('--assign',output.getvalue())
