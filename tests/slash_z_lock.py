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
                assert bpy.ops.object.uvfx_arc_edit(True)=={'FINISHED'}
            else:
                o=bpy.context.object
                pts=o.data.splines[0].bezier_points
                def move():
                    pts[2].select_control_point=pts[2].select_left_handle=pts[2].select_right_handle=True
                    bpy.ops.transform.translate(value=(.15,0,1))
                z=[p.z for p in (pts[2].handle_left,pts[2].co,pts[2].handle_right)]
                print(n,o.data.dimensions,z,pts[2].co.x,flush=True)
                if n==1:
                    assert not s.free_arc_z
                    move()
                elif n==2:
                    assert max(map(abs,z))<.00001 and pts[2].co.x>1.1
                    s.free_arc_z=True
                    move()
                elif n==3:
                    assert min(z)>.99
                    bpy.ops.ed.undo_push(message="Raised")
                    s.free_arc_z=False
                    move()
                    bpy.ops.ed.undo_push(message="Shift")
                elif n==4:
                    key("Z",ctrl=True)
                elif n==5:
                    assert abs(z[1]-1)<.001
                    key("Z",ctrl=True,shift=True)
                elif n==6:
                    assert max(abs(a-1) for a in z)<.001 and pts[2].co.x>1.4
                    assert bpy.ops.object.uvfx_slash_finish(True,apply=True)=={'FINISHED'}
                    assert bpy.ops.object.uvfx_slash('INVOKE_DEFAULT',edit_existing=True)=={'FINISHED'}
                    assert bpy.ops.object.uvfx_arc_edit(True)=={'FINISHED'}
                else:
                    assert abs(z[1]-1)<.001 and not s.free_arc_z
                    print('PASS',flush=True)
                    bpy.ops.wm.quit_blender()
                    return
        bpy.app.timers.register(lambda:stage(n+1),first_interval=.28)
    except:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(stage,first_interval=.65)
