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
                assert bpy.ops.object.uvfx_slash('INVOKE_DEFAULT')=={'FINISHED'}
                s.width_mode='CUSTOM'
                assert bpy.ops.object.uvfx_arc_edit(True)=={'FINISHED'}
            else:
                if n in (6,10,15):
                    s.ribbon_cross=not s.ribbon_cross
                    s.thickness=.1 if n!=10 else 0
                    s.segments=20+n
                    s.rows=n%4+1
                if n<=4:
                    key('TAB')
                elif n==5:
                    key('A')
                elif n<=19:
                    key('G')
                    w.event_simulate(type="MOUSEMOVE",value='NOTHING',x=815,y=815)
                    w.event_simulate(type="LEFTMOUSE",value='PRESS',x=815,y=815)
                    w.event_simulate(type="LEFTMOUSE",value='RELEASE',x=815,y=815)
                elif n<=43:
                    key('Z',ctrl=True)
                elif n<=67:
                    key('Z',ctrl=True,shift=True)
                else:
                    assert bpy.context.mode=='EDIT_CURVE' and 'curve' in m._slash_session
                    print('PASS',flush=True)
                    bpy.ops.wm.quit_blender()
                    return
        bpy.app.timers.register(lambda:stage(n+1),first_interval=0.085)
    except:
        traceback.print_exc()
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(stage,first_interval=.65)
