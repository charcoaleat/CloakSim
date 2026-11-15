import importlib
import inspect
import os
import sys


frame_file = inspect.currentframe().f_code.co_filename
this_file = frame_file if frame_file and not frame_file.startswith("<") else globals().get("__file__")

this_dir = os.path.dirname(os.path.abspath(this_file))
os.environ["CLOAK_SIM_DIR"] = this_dir
if this_dir not in sys.path:
    sys.path.insert(0, this_dir)

import cloak_sim_ui

importlib.reload(cloak_sim_ui)
