# Run in a disposable Blender 5.3 process with --factory-startup --enable-event-simulate --python.
# Require PASS on stdout. The interactive cases quit Blender.
import bpy,sys,os,traceback
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uv_effects_modifier as m
m.register()
import math
s=bpy.context.window_manager.uvfx_slash_preview
for style in ['ARC','ELBOW','STEP','LIGHTNING','FUNNEL','HELIX','GATHER']:
    s.style=style
    for depth in (0,.03):
        s.thickness=depth
        for flag in (False,True,False):
            s.ribbon_cross=flag
            v,f,uv=m.slash_geometry(s)
            counts=(len(v),len(f),sum(len(face)-2 for face in f))
            assert counts==m.effect_mesh_counts(s),(style,counts,m.effect_mesh_counts(s))
            assert sum(map(len,f))==len(uv)
            mesh,_=m.slash_mesh(s)
            assert not mesh.validate(),style
            assert min(p.area for p in mesh.polygons)>0,style
            if not flag: base=counts
            else: assert counts==tuple(2*i for i in base)
    print(style)
for shape in ('RING','STRIP'):
    for inner in (0,.6):
        for arc in (math.pi,math.tau):
            for flag in (False,True,False):
                assert bpy.ops.object.uvfx_mesh(shape=shape,segments=16,rows=3,inner_radius=inner,arc=arc,ribbon_cross=flag)=={'FINISHED'}
                ob=bpy.context.object
                me=ob.data
                assert ob['uvfx_mesh']['ribbon_cross']==flag
                assert len(me.polygons)==48*(1+flag)
                assert not me.validate()
                assert min(p.area for p in me.polygons)>0
                assert len(me.loops)==len(me.uv_layers.active.uv)
print('PASS')
