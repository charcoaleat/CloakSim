import importlib
import os
import sys


UI_MODULE = "cloak_sim_ui"


def run():
    tool_dir = os.path.dirname(os.path.abspath(__file__))
    os.environ["CLOAK_SIM_DIR"] = tool_dir
    if tool_dir not in sys.path:
        sys.path.insert(0, tool_dir)

    if UI_MODULE in sys.modules:
        return importlib.reload(sys.modules[UI_MODULE])
    return importlib.import_module(UI_MODULE)


def show():
    return run()
