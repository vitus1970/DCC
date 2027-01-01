"""One shared header and UI baseline for all DCC pages."""
from html import escape
VERSION = '1.5.0'
NAV = (('/', 'Liveansicht'), ('/playback', 'Wiedergabe'), ('/monitor', 'Systemmonitor'), ('/configuration', 'Konfiguration'))
CSS = """
:root{color-scheme:dark;--dcc-bg:#10151d;--dcc-panel:#19212c;--dcc-control:#303c4c;--dcc-border:#344154;--dcc-text:#e8edf5;--dcc-muted:#aab8ca;--dcc-active:#285487}
*{box-sizing:border-box}
html{overflow-y:scroll;scrollbar-gutter:stable}
body{background:var(--dcc-bg);color:var(--dcc-text);font:16px/1.45 system-ui,sans-serif;margin:0}
main{width:100%;max-width:1600px;margin:0 auto;padding:20px;min-width:0}
.dcc-header{display:block;margin:0 0 20px;padding:0 0 16px;border-bottom:1px solid var(--dcc-border)}
.dcc-headline{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin:0 0 16px}
.dcc-headline h1{font-size:25px;line-height:1.25;font-weight:700;margin:0;letter-spacing:-.025em}
.dcc-version{font-size:inherit;color:var(--dcc-muted)}
.dcc-nav{display:flex;gap:8px;flex-wrap:wrap;margin:0;padding:0;border:0;width:100%}
.dcc-nav a,button,input:not([type=checkbox]):not([type=range]),select{font:inherit;min-height:44px;background:var(--dcc-control);color:var(--dcc-text);border:1px solid transparent;border-radius:8px;padding:10px 12px;max-width:100%;min-width:0}
.dcc-nav a{display:inline-flex;align-items:center;justify-content:center;text-decoration:none}
.dcc-nav a[aria-current=page],button.primary{background:var(--dcc-active)}
button.stop{background:#633037}
button{cursor:pointer}button:disabled,select:disabled,input:disabled{opacity:.42;cursor:not-allowed}
button:focus-visible,select:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid #83baff;outline-offset:2px}
select,main .bar select{appearance:none;-webkit-appearance:none;padding-right:32px;background-image:linear-gradient(45deg,transparent 50%,#d1dce9 50%),linear-gradient(135deg,#d1dce9 50%,transparent 50%);background-position:calc(100% - 15px) center,calc(100% - 10px) center;background-size:5px 5px;background-repeat:no-repeat;text-overflow:ellipsis}
input[type=range]{accent-color:#79b8ff}input[type=checkbox]{accent-color:#79b8ff}
h2{font-size:19px;line-height:1.35}small,.muted{color:var(--dcc-muted)}
.panel,.cam{background:var(--dcc-panel);border-radius:12px;min-width:0}
.calendar button{min-height:34px;padding:4px;font-size:13px}.record{min-height:38px;font-size:14px;padding:8px}
[hidden]{display:none!important}
@media(max-width:650px){main{padding:10px}.dcc-headline h1{font-size:21px}.dcc-header{margin-bottom:14px;padding-bottom:12px}.dcc-headline{margin-bottom:12px}.dcc-nav{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}.dcc-nav a{font-size:14px}.dcc-headline .muted{font-size:12px}button,input:not([type=checkbox]):not([type=range]),select{font-size:14px}}
"""
def page(template, active):
    if isinstance(template, bytes):
        template=template.decode('utf-8')
    links=''.join(f'<a href="{url}"'+(' aria-current="page" class="active"' if url==active else '')+f'>{escape(label)}</a>' for url,label in NAV)
    extra=''
    header=f'<header class="dcc-header"><div class="dcc-headline"><h1>◉ DVR Control Center <span class="dcc-version">{VERSION}</span></h1>{extra}</div><nav class="dcc-nav" aria-label="Hauptnavigation">{links}</nav></header>'
    assert template.count('<!--DCC_HEADER-->')==1
    assert '</style>' in template
    return template.replace('<!--DCC_HEADER-->',header).replace('</style>',CSS+'</style>',1).encode('utf-8')
