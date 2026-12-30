"""Native keystore round trip, isolated from application profiles."""
import sys,tempfile
from pathlib import Path
from secure import Vault,require,envelope,unpack,new_id,digest
from cryptography.exceptions import InvalidTag

def check():
    require(sys.platform=='win32')
    from keyring.backends.Windows import WinVaultKeyring as Backend
    created=[]
    with tempfile.TemporaryDirectory() as folder:
        try:
            for name in ('Owner','Echo'):
                path=Path(folder)/name
                v=Vault(path,new=name)
                created.append(v.h['account'])
                raw=path.read_bytes()
                import json
                from secure import dump,dec,enc
                blob=json.loads(raw)
                data=bytearray(dec(blob['blob']))
                data[-1]^=1
                blob['blob']=enc(data)
                path.write_bytes(dump(blob))
                try:Vault(path)
                except InvalidTag:pass
                else:raise RuntimeError('Tamper accepted')
                finally:path.write_bytes(raw)
            a,b=[Vault(Path(folder)/name) for name in ('Owner','Echo')]
            a.trust(b.public())
            b.trust(a.public())
            uid=new_id()
            x=envelope(a,'Echo',uid,'Synthetic')
            y=envelope(b,'Owner',uid,unpack(b,x,uid,'Owner'),digest(x))
            require(unpack(a,y,uid,'Echo',digest(x))=='Synthetic')
        finally:
            for account in created:
                Backend().delete_password('Ppalli063-'+account,account)
    print('PASS: native key store, vault, tamper rejection, signed encrypted round trip')

if __name__=='__main__':
    check()
