# Run in a disposable Blender 4.5 or 5.3 process with --background --factory-startup --python.
# Require PASS on stdout.
import os
import sys

import bpy

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import uv_effects_modifier as m

m.register()
try:
    scene = bpy.context.scene
    wm = bpy.context.window_manager
    legacy_compositor = not hasattr(scene, "compositing_node_group")

    mesh = bpy.data.meshes.new("CompatMesh")
    mesh.from_pydata([(0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)], [], [(0, 1, 2, 3)])
    uv = mesh.uv_layers.new(name="UVMap")
    for index, loop in enumerate(uv.data):
        loop.uv = ((0, 0), (1, 0), (1, 1), (0, 1))[index]
    mesh.materials.append(bpy.data.materials.new("CompatMat"))
    obj = bpy.data.objects.new("CompatObj", mesh)
    bpy.context.collection.objects.link(obj)
    for selected in bpy.context.selected_objects:
        selected.select_set(False)
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    modifier = m.add_modifier(obj, "UVMap", "UV_Effects", "V")
    assert m.parameter_get(modifier, "Source UV") == "UVMap"
    assert m.parameter_get(modifier, "Output UV") == "UV_Effects"
    m.parameter_set(modifier, "Remap Strength", 0.4)
    m.parameter_set(modifier, "Soft Offset", 0.25)
    assert abs(m.parameter_get(modifier, "Remap Strength") - 0.4) < 1e-5
    assert abs(m.parameter_get(modifier, "Soft Offset") - 0.25) < 1e-5
    assert bpy.ops.object.uv_effects_reset("EXEC_DEFAULT") == {"FINISHED"}
    assert abs(m.parameter_get(modifier, "Remap Strength") - 1.0) < 1e-5

    def evaluated_uv():
        bpy.context.view_layer.update()
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
        attribute = evaluated.attributes.get("UV_Effects")
        return [tuple(item.vector) for item in attribute.data] if attribute else []

    baseline_uv = evaluated_uv()
    m.parameter_set(modifier, "Soft Offset", 1.0)
    assert evaluated_uv() != baseline_uv
    m.parameter_set(modifier, "Soft Offset", 0.0)
    assert evaluated_uv() == baseline_uv

    image = bpy.data.images.new("CompatImage", 8, 8)
    wm.uv_effects_image = image
    wm.uv_effects_preview = True
    assert bpy.ops.object.uv_effects_texture("EXEC_DEFAULT", mode="OUTPUT") == {"FINISHED"}
    preview = modifier.node_group.nodes.get("UV Effects Texture Preview")
    assert preview and preview.inputs["Selection"].default_value

    wm.uvfx_height = image
    wm.uvfx_displace = True
    displacement = obj.modifiers.get(f"UVFX Displacement Preview {modifier.persistent_uid}")
    assert displacement and displacement.show_viewport
    assert displacement.node_group.nodes["Height UV"].inputs["Name"].default_value == "UV_Effects"
    wm.uvfx_vertex_source = True
    assert displacement.node_group.nodes["Height UV"].inputs["Name"].default_value == "UVMap"

    wm.uvfx_flow = image
    wm.uvfx_distort = True
    material = preview.inputs["Material"].default_value
    assert material.node_tree.nodes.get("UVFX Flow Map") is not None

    assert not scene.compositing_node_group if not legacy_compositor else not scene.use_nodes
    wm.uvfx_glow = True
    if legacy_compositor:
        assert scene.use_nodes and scene.node_tree.get("uvfx_glow_preview")
        tree = scene.node_tree
        assert tree.nodes["UVFX Glow"].glare_type == "FOG_GLOW"
        composite = next(node for node in tree.nodes if node.bl_idname == "CompositorNodeComposite")
        assert any(link.from_node.name == "UVFX Glow" and link.to_node == composite for link in tree.links)
    else:
        tree = scene.compositing_node_group
        assert tree and tree.get("uvfx_glow_preview")
        assert "Type" in tree.nodes["UVFX Glow"].inputs
    wm.uvfx_glow = False
    if legacy_compositor:
        assert not scene.use_nodes and scene.node_tree.nodes.get("UVFX Glow") is None
    else:
        assert scene.compositing_node_group is None

    settings = wm.uvfx_slash_preview
    settings.style = "GATHER"
    settings.gather_atlas = True
    settings.gather_atlas_axis = "V"
    settings.gather_atlas_tiles = 10
    gather_mesh, _ = m.slash_mesh(settings)
    origin = gather_mesh.attributes.get("UVFX Atlas Origin")
    size = gather_mesh.attributes.get("UVFX Atlas Size")
    assert origin is not None and size is not None
    assert len(origin.data) == len(gather_mesh.polygons) and len(size.data) == len(gather_mesh.polygons)
    bpy.data.meshes.remove(gather_mesh)

    wm.uvfx_displace = False
    wm.uvfx_distort = False
    wm.uvfx_vertex_source = False
    wm.uv_effects_preview = False
    print("PASS compatibility API", flush=True)
finally:
    m.unregister()
