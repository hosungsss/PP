from types import SimpleNamespace
from unittest.mock import Mock
import threading
import fast156, browser155, login_center


def test_windows_google_installed_after_start(tmp_path,monkeypatch):
    root=tmp_path/'한글 사용자'/'AppData'/'Local'
    exe=root/'agy/bin/agy.exe'
    exe.parent.mkdir(parents=True)
    exe.touch()
    monkeypatch.setenv('LOCALAPPDATA',str(root))
    monkeypatch.setattr(fast156,'os',SimpleNamespace(name='nt',environ=__import__('os').environ))
    monkeypatch.setattr(fast156.shutil,'which',lambda *a:None)
    assert fast156.agy()==exe.resolve()
    signal=threading.Event()
    launch=Mock(side_effect=lambda *a:signal.set())
    monkeypatch.setattr(browser155,'handoff',launch)
    login_center.start('Gemini')
    assert signal.wait(2)
    assert launch.call_args.args[:2]==('Antigravity',[str(exe.resolve()),'login'])


def test_recover_after_failed_browser(monkeypatch,tmp_path):
    exe=tmp_path/'agy.exe'
    monkeypatch.setattr(fast156,'agy',lambda:exe)
    monkeypatch.setattr(browser155,'_failed',{'Gemini'})
    command=Mock(return_value=SimpleNamespace(returncode=0))
    monkeypatch.setattr(fast156,'command',command)
    assert login_center.check('Gemini')[0]=='ok'
    assert command.call_args.args[:2]==(exe,['login','--status'])
    assert browser155.status('Gemini') is None


def test_missing_personal_cli_opens_official_guide(monkeypatch,tmp_path):
    monkeypatch.setattr(fast156,'agy',lambda:None)
    monkeypatch.setattr(login_center.gemini_agent,'CLI',tmp_path/'missing')
    opened=Mock()
    monkeypatch.setattr(login_center,'open_site',opened)
    assert not login_center.personal_google()
    opened.assert_called_once_with('https://antigravity.google/docs/getting-started/?app=antigravity&tab=cli')
