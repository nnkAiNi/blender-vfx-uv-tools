# Run in a disposable Blender 5.3 process with --factory-startup --enable-event-simulate --python.
# Require PASS on stdout. The interactive cases quit Blender.
import bpy,sys,os,traceback
sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uv_effects_modifier as m
m.register()
def stage(n=0):
    try:
        a=next(a for a in bpy.context.screen.areas if a.type=='VIEW_3D')
        r=next(r for r in a.regions if r.type=='WINDOW')
        w=bpy.context.window
        with bpy.context.temp_override(area=a,region=r):
            s=bpy.context.window_manager.uvfx_slash_preview
            def key(k,**kw):
                for v in ['PRESS','RELEASE']:
                    w.event_simulate(type=k,value=v,x=800,y=800,**kw)
            if n==0:
                key('ESC')
                bpy.ops.object.uvfx_slash('INVOKE_DEFAULT')
                s.head_width=.001
                s.middle_width=.73
                s.tail_width=.03
                s.ribbon_cross=True
                assert s.width_mode=='SMOOTH'
                for mode in ['SMOOTH','LINEAR']:
                    s.width_mode=mode
                    print(mode,[round(m.slash_width(s,t),5) for t in (.475,.5,.525)],flush=True)
                s.width_mode='CUSTOM'
            elif n==1:
                node=m.width_editor()
                assert node
                node.mapping.curves[0].points.new(.25,.2)
            elif n==2:
                assert abs(m.slash_width(s,.25)-.146)<.01,m.slash_width(s,.25)
                assert bpy.ops.object.uvfx_slash_finish(True,apply=True)=={'FINISHED'}
                assert bpy.ops.object.uvfx_slash('INVOKE_DEFAULT',edit_existing=True)=={'FINISHED'}
            else:
                assert len(m.width_editor().mapping.curves[0].points)==4
                assert abs(m.slash_width(s,.25)-.146)<.01
                bpy.ops.object.uvfx_slash_finish(apply=False)
                assert not any(t.name.startswith('.UVFX Width') for t in bpy.data.node_groups)
                print('PASS',flush=True)
                bpy.ops.wm.quit_blender()
                return
        bpy.app.timers.register(lambda:stage(n+1),first_interval=0.3)
    except:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(stage,first_interval=.65)
