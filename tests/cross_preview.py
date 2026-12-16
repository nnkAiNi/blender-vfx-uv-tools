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
                for style in ('ARC','ELBOW','STEP','LIGHTNING','FUNNEL','HELIX'):
                    assert bpy.ops.object.uvfx_slash('INVOKE_DEFAULT',style=style)=={'FINISHED'}
                    s.style=style
                    s.thickness=.02
                    m.flush_slash_preview()
                    obj=m._slash_session["preview"]
                    uid=obj.data.session_uid
                    for state in (True,False,True):
                        s.ribbon_cross=state
                        m.flush_slash_preview()
                        assert obj.data.session_uid==uid
                        assert len(obj.data.vertices)==m.effect_mesh_counts(s)[0]
                    assert bpy.ops.object.uvfx_slash_finish(True,apply=True)=={'FINISHED'}
                    original=bpy.context.object
                    assert original["uvfx_slash"]["ribbon_cross"]
                    assert bpy.ops.object.uvfx_slash("INVOKE_DEFAULT",edit_existing=True)=={'FINISHED'}
                    assert s.ribbon_cross
                    s.ribbon_cross=False
                    m.flush_slash_preview()
                    assert m._slash_session['rebuild']
                    assert bpy.ops.object.uvfx_slash_finish(apply=False)=={'FINISHED'}
                    assert original["uvfx_slash"]["ribbon_cross"] and not original.hide_get()
                    print(style,flush=True)
            elif n<=7:
                key('Z',ctrl=True,shift=n>4)
            else:
                print('PASS',flush=True)
                bpy.ops.wm.quit_blender()
                return
        bpy.app.timers.register(lambda:stage(n+1),first_interval=0.085)
    except:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(stage,first_interval=.65)
