"""Cover-upgrade the real old APK on an emulator; preserve and restore its session.

Set ADB, AAPT, APKSIGNER, JAVA_HOME and ALAN_UPGRADE_{DEVICE,OLD_APK,NEW_APK,TEST_APK}.
All private backups and receipts remain under PARITY_OUT, never source control.
"""
import hashlib,json,os,re,subprocess,xml.etree.ElementTree as ET
from pathlib import Path

pkg='dev.learning.agent.lan';device=os.environ['ALAN_UPGRADE_DEVICE']
assert re.fullmatch(r'emulator-\d+',device),'Use the dedicated emulator, never a personal phone'
adb=[os.environ['ADB'],'-s',device]
out=Path(os.getenv('PARITY_OUT','.local/upstream-parity'));out.mkdir(parents=True,exist_ok=True)
old=Path(os.environ['ALAN_UPGRADE_OLD_APK']);new=Path(os.environ['ALAN_UPGRADE_NEW_APK']);test=Path(os.environ['ALAN_UPGRADE_TEST_APK'])
report={'case':'real-apk-cover-upgrade','device':device,'application':pkg,'checks':[],'status':'running'}
def call(args,**kw):return subprocess.check_output(args,**kw)
def check(name,value):report['checks'].append({'name':name,'passed':bool(value)});assert value,name
def manifest(file):
 text=call([os.environ['AAPT'],'dump','badging',str(file)],text=True)
 match=re.search(r"package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'",text)
 assert match,'APK manifest unavailable'
 return {'package':match[1],'code':int(match[2]),'version':match[3]}
def certificate(file):
 text=call([os.environ['APKSIGNER'],'verify','--print-certs',str(file)],text=True)
 return re.search(r'certificate SHA-256 digest: ([a-f0-9]+)',text)[1]
def preferences():
 raw=call(adb+['exec-out','run-as',pkg,'cat','shared_prefs/classroom.xml'])
 return raw,{e.attrib['name']:e.text for e in ET.fromstring(raw)}
installed=False
try:
 report['old']=manifest(old);report['new']=manifest(new)
 check('same_formal_package',report['old']['package']==report['new']['package']==pkg)
 check('increasing_version_code',report['new']['code']>report['old']['code'])
 report['certificate_sha256']=certificate(old)
 check('same_verified_signing_certificate',report['certificate_sha256']==certificate(new))
 check('installed_version_is_the_real_old_version',f"versionCode={report['old']['code']} "in call(adb+['shell','dumpsys','package',pkg],text=True))
 raw,before=preferences()
 check('old_encrypted_session_exists',bool(before.get('encryptedToken'))and bool(before.get('identity')))
 (out/'formal-upgrade-preferences-before.xml').write_bytes(raw)
 with(out/'formal-upgrade-data-before.tar').open('wb')as f:subprocess.run(adb+['exec-out','run-as',pkg,'tar','-cf','-','files','shared_prefs'],stdout=f,check=True)
 report['old_apk_sha256']=hashlib.sha256(old.read_bytes()).hexdigest();report['new_apk_sha256']=hashlib.sha256(new.read_bytes()).hexdigest()
 subprocess.run(adb+['shell','am','force-stop',pkg],check=True)
 response=call(adb+['install','-r',str(new)],text=True);installed=True
 check('cover_install_succeeded_without_uninstall','Success'in response)
 subprocess.run(adb+['install','-r',str(test)],check=True,stdout=subprocess.DEVNULL)
 account=before['identity'].split('|',1)[1];origin=before['origin']
 args=['shell','am','instrument','-w','-e','class','dev.learning.agent.UpgradeAcceptanceTest#restoresExistingEncryptedSessionAfterCoverInstall','-e','expectedOrigin',origin,'-e','expectedAccount',account,pkg+'.test/androidx.test.runner.AndroidJUnitRunner']
 text=call(adb+args,text=True,timeout=120);(out/'formal-upgrade-instrumentation.log').write_text(text,encoding='utf8')
 check('app_decrypts_and_restores_old_session','OK (1 test)'in text)
 _,after=preferences()
 for key in ('origin','identity','encryptedToken'):check('preserved_'+key,before[key]==after.get(key))
 report['status']='passed'
except Exception as exc:report.update(status='failed',error=str(exc));raise
finally:
 if installed:
  subprocess.run(adb+['shell','am','force-stop',pkg],check=True)
  response=call(adb+['install','-r','-d',str(old)],text=True)
  report['restored_old_apk']='Success'in response
  with(out/'formal-upgrade-data-before.tar').open('rb')as source:subprocess.run(adb+['shell','run-as',pkg,'tar','-xf','-'],stdin=source,check=True)
  _,restored=preferences();report['restored_original_session']=all(restored.get(k)==before.get(k)for k in('origin','identity','encryptedToken'))
 (out/'formal-apk-upgrade.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
 print(json.dumps(report,ensure_ascii=False))
