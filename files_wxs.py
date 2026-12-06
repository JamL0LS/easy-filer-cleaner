"""Write files.wxs: one installer component per file in PyInstaller's onedir output.

  python files_wxs.py dist/app > files.wxs

wixl-heat can't give 8.3 short names, and Windows Installer wants "SHORT|Long Name" for names
like "Easy Filer Cleaner.exe" or "_internal", so this writes them itself (F0001, D0001, ...).
"""
import os, sys
from xml.sax.saxutils import quoteattr


def main(root):
    n = 0
    out = ['<?xml version="1.0" encoding="utf-8"?>', '<Wix xmlns="http://schemas.microsoft.com/wix/2006/wi"><Fragment>']
    comps = []

    def walk(d, depth):
        nonlocal n
        pad = "  " * depth
        for name in sorted(os.listdir(d)):
            p = os.path.join(d, name)
            n += 1
            if os.path.isdir(p):
                out.append(f'{pad}<Directory Id="d{n}" Name={quoteattr(f"D{n:05d}|{name}")}>')
                walk(p, depth + 1)
                out.append(f"{pad}</Directory>")
            else:
                comps.append(f"c{n}")
                out.append(f'{pad}<Component Id="c{n}" Guid="*" Win64="yes"><File Id="f{n}" KeyPath="yes" '
                           f'Name={quoteattr(f"F{n:05d}|{name}")} Source={quoteattr(p)}/></Component>')

    out.append('<DirectoryRef Id="INSTALLDIR">')
    walk(root, 1)
    out.append("</DirectoryRef>")
    out.append('<ComponentGroup Id="AppFiles">' + "".join(f'<ComponentRef Id="{c}"/>' for c in comps) + "</ComponentGroup>")
    out.append("</Fragment></Wix>")
    return "\n".join(out)


if __name__ == "__main__":
    print(main(sys.argv[1]))
