import sys
import tempfile
import os
import json

_FORBIDDEN = ("pyautogui","pynput","keyboard","mouse","pywinauto","uiautomation","ahk","autoit","pyHook","pyhk")
class _Blocker:
    def find_spec(self, fullname, path=None, target=None):
        if fullname and fullname.split(".")[0] in _FORBIDDEN:
            raise ImportError("global input forbidden: %s" % fullname)
        return None
if not any(getattr(f,"__class__",None).__name__=="_Blocker" for f in sys.meta_path):
    sys.meta_path.insert(0, _Blocker())

def run_inspire_code(code: str):
    try:
        # Ejecutar dentro del contexto de Inspire si está disponible
        # Usar exec en namespace con hwx
        ns = {}
        try:
            import hwx.inspire as inspire
            ns['inspire'] = inspire
            ns['hwx'] = __import__('hwx', fromlist=[''])
        except Exception as e:
            ns['_import_err'] = str(e)
        exec(code, ns, ns)
        return {'ok': True}
    except Exception as e:
        return {'ok': False, 'error': str(e)}

def main():
    try:
        if len(sys.argv) > 1 and sys.argv[1] == '--json':
            data = sys.stdin.read()
            payload = json.loads(data)
            code = payload.get('code','')
            res = run_inspire_code(code)
            print(json.dumps(res))
        else:
            # archivo
            if len(sys.argv) > 1:
                with open(sys.argv[1], encoding='utf-8') as f:
                    code = f.read()
                res = run_inspire_code(code)
                print(json.dumps(res))
            else:
                print(json.dumps({'ok':False,'error':'no code'}))
    except Exception as e:
        print(json.dumps({'ok':False,'error':str(e)}))

if __name__ == '__main__':
    main()
