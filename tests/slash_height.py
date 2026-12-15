# Run in a disposable Blender 4.5/5.3 process with --factory-startup --enable-event-simulate --python.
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
                assert bpy.ops.object.uvfx_slash('INVOKE_DEFAULT')=={'FINISHED'}
                s.free_arc_z=True
                assert bpy.ops.object.uvfx_arc_edit(True)=={'FINISHED'}
            else:
                o=bpy.context.object
                pts=o.data.splines[0].bezier_points
                if n==1:
                    assert o.data.dimensions=='3D'
                    pts[2].select_control_point=pts[2].select_left_handle=pts[2].select_right_handle=True
                    bpy.ops.transform.translate(value=(0,0,1))
                    bpy.ops.ed.undo_push(message='Z')
                else:
                    z=sum(m._slash_session['preview'].data.vertices[i].co.z for i in (80,83))/2
                    print(n,z,flush=True)
                    assert abs(z-(0 if n==3 else 1))<.01
                    if n==2: key('Z',ctrl=True)
                    elif n==3: key('Z',ctrl=True,shift=True)
                    else:
                        assert bpy.ops.object.uvfx_slash_finish(True,apply=True)=={'FINISHED'}
                        assert abs(sum(bpy.context.object.data.vertices[i].co.z for i in (80,83))/2-1)<.01
                        print('PASS',flush=True)
                        bpy.ops.wm.quit_blender()
                        return
        bpy.app.timers.register(lambda:stage(n+1),first_interval=.28)
    except:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(stage,first_interval=.65)
