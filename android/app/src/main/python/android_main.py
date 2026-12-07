"""Started by MainActivity: runs the desktop app's local server inside the phone app and returns its address."""
import os
import threading
from http.server import ThreadingHTTPServer


def start(bridge, files_dir, cache_dir, storage):
    # Before importing efc_app, which reads these on import: home is shared storage (Download, DCIM...),
    # settings and the last scan stay in the app's private folder, and the Trash sits on shared storage
    # so deleting a file is an instant rename, not a copy. Its name starts with "." so scans skip it.
    os.environ.update(HOME=storage, LOCALAPPDATA=files_dir, TEMP=cache_dir,
                      EFC_TRASH=os.path.join(storage, ".EasyFilerCleaner Trash"))
    import efc_app
    efc_app.ANDROID = bridge
    efc_app.load_last_scan()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), efc_app.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{srv.server_address[1]}/?t={efc_app.TOKEN}"
