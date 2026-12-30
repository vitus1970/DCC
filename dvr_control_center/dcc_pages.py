from pathlib import Path
from dcc_ui import page

SETTINGS=page(Path(__file__).with_name('dcc_config.html').read_bytes(),'/configuration')
