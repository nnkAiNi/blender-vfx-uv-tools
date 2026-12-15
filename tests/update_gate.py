# Run in a disposable Blender 4.5/5.3 process with --background --factory-startup --python.
# Require PASS on stdout.
import bpy
import queue
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uv_effects_modifier as m

messages = []
m.uvfx_update_popup = lambda message, icon="INFO": messages.append(message)

# A pending preview session must not leave the update timer looping silently.
m._slash_session["preview"] = "dummy"
m._update_job = queue.Queue()
m._update_job.put((b"fake", None))
assert m.finish_uvfx_update() is None
assert m._update_job is None
assert messages[-1] == "请先确认或取消当前特效预览，再检查更新"
m._slash_session.clear()

# Clicking check-update during a preview reports why and stays clickable.
import addon_utils
original_check = addon_utils.check
addon_utils.check = lambda name: (None, True)
try:
    m.register()
    m._slash_session["preview"] = "dummy"
    result = bpy.ops.object.uvfx_update()
    assert result == {"CANCELLED"}
    assert m._update_job is None
    assert messages[-1] == "请先确认或取消当前特效预览，再检查更新"
finally:
    addon_utils.check = original_check
    m._slash_session.clear()
    m.unregister()

# Errors still show a message and re-enable the button.
messages.clear()
m._update_job = queue.Queue()
m._update_job.put((None, RuntimeError("boom")))
assert m.finish_uvfx_update() is None
assert m._update_job is None
assert messages[-1] == "更新失败：boom"

print("PASS update gate", flush=True)
