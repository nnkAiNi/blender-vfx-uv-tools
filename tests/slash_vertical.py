# Run in a disposable Blender 4.5/5.3 process with --factory-startup --enable-event-simulate --python.
# Require PASS on stdout. The interactive cases quit Blender.
import bpy,sys,os,traceback
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uv_effects_modifier as m
m.register()
import json,math
s=bpy.context.window_manager.uvfx_slash_preview
s.arc_custom=True
s.arc_path=json.dumps([[[0,0,-1],[0,0,0],[0,0,1]],[[0,0,2],[0,0,3],[0,0,4]]])
s.thickness=.15
v,f,u=m.slash_geometry(s)
assert len(v)==328 and len(u)==len(f)*4
assert abs(v[160][2]-3)<1e-5
assert all(abs(math.dist(v[i],v[i+164])-.15)<1e-5 for i in range(164))
s.arc_path=json.dumps([[[-1,0],[0,0],[1,0]],[[2,0],[3,0],[4,0]]])
s.thickness=0
v,f,u=m.slash_geometry(s)
assert max(abs(p[2]) for p in v)==0
assert abs(v[160][0]-3)<1e-5
print('PASS vertical thickness and legacy')
