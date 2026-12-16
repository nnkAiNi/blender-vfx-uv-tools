bl_info = {
    "name": "UV Effects Modifier",
    "author": "nnk",
    "version": (0, 4, 61),
    "blender": (4, 5, 0),
    "location": "Object > UV Effects",
    "category": "Object",
}

from functools import lru_cache
import json
import math

import bpy


def build_group(source, target, radial_axis):
    tree = bpy.data.node_groups.new("UV Effects", "GeometryNodeTree")
    try:
        configure_group(tree, source, target, radial_axis)
        tree["uv_effects_modifier"] = True
    except Exception:
        bpy.data.node_groups.remove(tree)
        raise
    return tree


def configure_group(tree, source, target, radial_axis):
    def socket(name, kind, direction="INPUT", default=None):
        if hasattr(tree, "interface"):
            item = tree.interface.new_socket(name, in_out=direction, socket_type=kind)
        else:
            sockets = tree.inputs if direction == "INPUT" else tree.outputs
            item = sockets.new(kind, name)
        if default is not None:
            item.default_value = default
        return item

    socket("Geometry", "NodeSocketGeometry")
    socket("Geometry", "NodeSocketGeometry", "OUTPUT")
    socket("Source UV", "NodeSocketString", default=source)
    socket("Output UV", "NodeSocketString", default=target)
    strength = socket("Remap Strength", "NodeSocketFloat", default=1.0)
    strength.min_value = 0.0
    strength.max_value = 1.0
    socket("Soft Offset", "NodeSocketFloat", default=0.0)

    def node(kind, x_pos, y_pos, label=""):
        result = tree.nodes.new(kind)
        result.location = (x_pos, y_pos)
        result.label = label
        return result

    link = tree.links.new
    inputs = node("NodeGroupInput", -800, 250).outputs
    output = node("NodeGroupOutput", 960, 250).inputs
    read = node("GeometryNodeInputNamedAttribute", -590, -40)
    read.data_type = "FLOAT_VECTOR"
    link(inputs["Source UV"], read.inputs["Name"])
    split = node("ShaderNodeSeparateXYZ", -380, -40)
    link(read.outputs["Attribute"], split.inputs[0])
    radial, tangent = (0, 1) if radial_axis == "U" else (1, 0)
    coordinate = split.outputs[radial]

    remap = node("ShaderNodeFloatCurve", -150, 0, "Stretch / Squeeze")
    remap.width = 235
    link(inputs["Remap Strength"], remap.inputs[0])
    link(coordinate, remap.inputs[1])

    falloff = node("ShaderNodeFloatCurve", -150, -310, "Soft Offset Falloff")
    falloff.width = 235
    link(coordinate, falloff.inputs[1])
    weight = node("ShaderNodeMath", 120, -310)
    weight.operation = "MULTIPLY"
    link(falloff.outputs[0], weight.inputs[0])
    link(inputs["Soft Offset"], weight.inputs[1])
    offset = node("ShaderNodeMath", 310, -310)
    offset.operation = "ADD"
    link(split.outputs[tangent], offset.inputs[0])
    link(weight.outputs[0], offset.inputs[1])
    combine = node("ShaderNodeCombineXYZ", 500, -40)
    link(remap.outputs[0], combine.inputs[radial])
    link(offset.outputs[0], combine.inputs[tangent])

    store = node("GeometryNodeStoreNamedAttribute", 730, 250)
    store.domain = "CORNER"
    store.data_type = "FLOAT2"
    link(inputs["Geometry"], store.inputs["Geometry"])
    link(inputs["Output UV"], store.inputs["Name"])
    link(read.outputs["Exists"], store.inputs["Selection"])
    link(combine.outputs[0], next(sock for sock in store.inputs if sock.name == "Value" and sock.enabled))
    link(store.outputs["Geometry"], output["Geometry"])


def add_modifier(obj, source, target, axis):
    tree = build_group(source, target, axis)
    modifier = obj.modifiers.new("UV Effects", "NODES")
    modifier.node_group = tree
    return modifier


class OBJECT_OT_uv_effects_add(bpy.types.Operator):
    bl_idname = "object.uv_effects_add"
    bl_label = "Add UV Effects Modifier"
    bl_options = {"REGISTER", "UNDO"}

    source: bpy.props.StringProperty(name="Source UV")
    target: bpy.props.StringProperty(name="Output UV", default="UV_Effects")
    axis: bpy.props.EnumProperty(name="Remap Axis", items=(("U", "U", ""), ("V", "V", "")), default="V")

    @classmethod
    def poll(cls, context):
        obj = context.object
        return obj is not None and obj.type == "MESH" and context.mode == "OBJECT"

    def invoke(self, context, event):
        active = context.object.data.uv_layers.active
        self.source = active.name if active else "UVMap"
        return context.window_manager.invoke_props_dialog(self)

    def draw(self, context):
        self.layout.prop_search(self, "source", context.object.data, "uv_layers")
        self.layout.prop(self, "target")
        self.layout.prop(self, "axis")

    def execute(self, context):
        obj = context.object
        target = self.target.strip()
        if not obj.data.uv_layers.get(self.source) or not target:
            self.report({"ERROR"}, "Choose an existing source UV and a non-empty output name.")
            return {"CANCELLED"}
        existing = obj.data.attributes.get(target)
        if existing and (existing.data_type != "FLOAT2" or existing.domain != "CORNER"):
            self.report({"ERROR"}, "Output name conflicts with a non-UV attribute.")
            return {"CANCELLED"}
        add_modifier(obj, self.source, target, self.axis)
        return {"FINISHED"}


class OBJECT_OT_uv_effects_demo(bpy.types.Operator):
    bl_idname = "object.uv_effects_demo"
    bl_label = "Create UV Effects Ring Demo"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        segments = 32
        vertices = [
            (radius * math.cos(math.tau * step / segments), radius * math.sin(math.tau * step / segments), 0)
            for step in range(segments) for radius in (0.65, 1.0)
        ]
        faces = [
            (2 * step, 2 * step + 1, 2 * ((step + 1) % segments) + 1, 2 * ((step + 1) % segments))
            for step in range(segments)
        ]
        mesh = bpy.data.meshes.new("UV Effects Ring")
        mesh.from_pydata(vertices, [], faces)
        uv = mesh.uv_layers.new(name="UVMap")
        for face in mesh.polygons:
            start = face.index / segments
            end = (face.index + 1) / segments
            for index, point in zip(face.loop_indices, ((start, 0), (start, 1), (end, 1), (end, 0))):
                uv.data[index].uv = point
        obj = bpy.data.objects.new("UV Effects Ring", mesh)
        context.collection.objects.link(obj)
        obj.location = context.scene.cursor.location

        subdivision = obj.modifiers.new("Change Levels to Test", "SUBSURF")
        subdivision.subdivision_type = "SIMPLE"
        subdivision.levels = 2
        modifier = add_modifier(obj, "UVMap", "UV_Effects", "V")
        curve = next(node for node in modifier.node_group.nodes if node.label == "Stretch / Squeeze")
        curve.mapping.curves[0].points.new(0.72, 0.3)
        curve.mapping.update()

        material = bpy.data.materials.new("UV Effects Checker")
        material.use_nodes = True
        nodes = material.node_tree.nodes
        uv_node = nodes.new("ShaderNodeUVMap")
        uv_node.uv_map = "UV_Effects"
        uv_node.location = (-600, 0)
        checker = nodes.new("ShaderNodeTexChecker")
        checker.location = (-350, 0)
        checker.inputs["Scale"].default_value = 12
        material.node_tree.links.new(uv_node.outputs["UV"], checker.inputs["Vector"])
        material.node_tree.links.new(checker.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
        mesh.materials.append(material)
        for selected in context.selected_objects:
            selected.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        return {"FINISHED"}


def is_uv_effect(modifier):
    if modifier.type != "NODES" or not modifier.node_group:
        return False
    tree = modifier.node_group
    if tree.get("uv_effects_modifier"):
        return True
    labels = {node.label for node in tree.nodes if node.bl_idname == "ShaderNodeFloatCurve"}
    return {"Stretch / Squeeze", "Soft Offset Falloff"} <= labels


def active_effect(context):
    obj = context.object
    if not obj or obj.type != "MESH":
        return None
    effects = [mod for mod in obj.modifiers if is_uv_effect(mod)]
    return obj.modifiers.active if obj.modifiers.active in effects else next(reversed(effects), None)


def parameter_socket(modifier, name):
    return next(item for item in modifier.node_group.interface.items_tree if item.name == name)


def parameter_get(modifier, name):
    socket = parameter_socket(modifier, name)
    if hasattr(modifier, "properties"):
        return getattr(modifier.properties.inputs, socket.identifier).value
    return modifier.get(socket.identifier, socket.default_value)


def parameter_set(modifier, name, value):
    socket = parameter_socket(modifier, name)
    if hasattr(modifier, "properties"):
        getattr(modifier.properties.inputs, socket.identifier).value = value
    else:
        modifier[socket.identifier] = value
        # Plain ID-property edits in Blender 4.5 do not tag the owner; the UI does it via RNA.
        owner = getattr(modifier, "id_data", None)
        if owner is not None and hasattr(owner, "update_tag"):
            owner.update_tag()


def parameter_path(modifier, name):
    socket = parameter_socket(modifier, name)
    if hasattr(modifier, "properties"):
        return getattr(modifier.properties.inputs, socket.identifier), "value"
    return modifier, f'["{socket.identifier}"]'


def uv_edges(mesh, name):
    layer = mesh.uv_layers.get(name)
    if not layer:
        return []
    stride = max(1, math.ceil(len(mesh.polygons) / 6000))
    vertices = []
    for index in range(0, len(mesh.polygons), stride):
        face = mesh.polygons[index]
        start = face.loop_start
        end = start + face.loop_total
        for corner in range(start, end):
            following = corner + 1 if corner + 1 < end else start
            vertices.extend((tuple(layer.uv[corner].vector), tuple(layer.uv[following].vector)))
    return vertices


def preview_texture_batch(mesh, source, target, origin, bottom, scale, min_u, min_v, shader, make_batch):
    source_layer = mesh.uv_layers.get(source)
    target_layer = mesh.uv_layers.get(target)
    if not source_layer or not target_layer:
        return None
    mesh.calc_loop_triangles()
    if len(mesh.loop_triangles) > 24000:
        return None
    positions, samples = [], []
    source_uv, target_uv = source_layer.uv, target_layer.uv
    for triangle in mesh.loop_triangles:
        for corner in triangle.loops:
            u_coord, v_coord = source_uv[corner].vector
            positions.append((origin + (u_coord - min_u) * scale, bottom + (v_coord - min_v) * scale))
            samples.append(tuple(target_uv[corner].vector))
    return make_batch(shader, "TRIS", {"pos": positions, "texCoord": samples}) if positions else None


def preview_layout(points, width, height):
    left, bottom = 30, 70
    side = min(270, width - 2 * left, height * 0.42)
    if side < 72:
        return None

    min_u = min_v = 0.0
    max_u = max_v = 1.0
    for u_coord, v_coord in points:
        min_u = min(min_u, u_coord)
        max_u = max(max_u, u_coord)
        min_v = min(min_v, v_coord)
        max_v = max(max_v, v_coord)
    scale = side / max(max_u - min_u, max_v - min_v)
    return left, bottom, side, scale, min_u, min_v


def preview_uv_data(context, modifier, obj=None):
    obj = obj if obj is not None else context.object
    mesh = obj.evaluated_get(context.evaluated_depsgraph_get()).data
    source = parameter_get(modifier, "Source UV")
    target = parameter_get(modifier, "Output UV")
    if context.mode == "EDIT_MESH" and not (modifier.show_viewport and modifier.show_in_editmode
                                            and mesh.uv_layers.get(target)):
        source = target = obj.data.uv_layers.active.name if obj.data.uv_layers.active else ""
    return mesh, source, target


def edit_uv_preview_data(mesh, name, select_mode):
    import bmesh

    # Creating Python loop wrappers can add a BMesh layer and invalidate pointers held by a native UV transform.
    # Only traverse the copy so Blender can keep using the original edit mesh during redraw.
    snapshot = bmesh.from_edit_mesh(mesh).copy()
    points, borders, dots = [], [], set()
    try:
        layer = snapshot.loops.layers.uv.get(name)
        if layer is None:
            return points, borders, dots
        vertices, edges, faces = select_mode
        step = max(1, math.ceil(len(snapshot.faces) / 6000))
        for index, face in enumerate(snapshot.faces):
            if face.hide:
                continue
            draw_face = index % step == 0
            selected_face = faces and face.select
            for loop in face.loops:
                selected_edge = edges and loop.edge.select and not loop.edge.hide
                selected_vertex = vertices and loop.vert.select and not loop.vert.hide
                if not (draw_face or selected_face or selected_edge or selected_vertex):
                    continue
                coord = tuple(loop[layer].uv)
                if draw_face or selected_face or selected_edge:
                    following = tuple(loop.link_loop_next[layer].uv)
                    if draw_face:
                        points.extend((coord, following))
                    if selected_face or selected_edge:
                        borders.extend((coord, following))
                        if coord == following:
                            dots.add(coord)
                if selected_vertex:
                    dots.add(coord)
        return points, borders, dots
    finally:
        snapshot.free()


def draw_uv_preview():
    context = bpy.context
    if not context.window_manager.uv_effects_preview:
        return
    modifier = active_effect(context)
    gather_material = _slash_session.get("gather_material") if context.mode == "OBJECT" else None
    preview_obj = _slash_session.get("preview") if gather_material else None
    if not preview_obj and context.mode == "OBJECT" and modifier:
        preview_obj = slash_preview_for(context.object)
        if preview_obj:
            modifier = preview_obj.modifiers.get(modifier.name) or modifier
    region = context.region
    if not region or (context.mode != "EDIT_MESH"
                      and (context.mode != "OBJECT" or not (modifier or preview_obj))):
        return

    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader

    selected_edges, selected_points = [], set()
    if context.mode == "EDIT_MESH":
        edit_mesh = context.edit_object.data
        active = edit_mesh.uv_layers.active
        target = active.name if active else ""
        after, selected_edges, selected_points = edit_uv_preview_data(
            edit_mesh, target, context.tool_settings.mesh_select_mode
        )
    elif gather_material and preview_obj:
        mesh = preview_obj.data
        target = gather_material.node_tree.nodes["UVFX Gather UV"].uv_map
        after = uv_edges(mesh, target)
    else:
        mesh, source, target = preview_uv_data(context, modifier, preview_obj)
        if not mesh:
            return
        after = uv_edges(mesh, target)
    layout = preview_layout([*after, *selected_edges, *selected_points], region.width, region.height)
    if layout is None:
        return
    left, bottom, side, scale, min_u, min_v = layout
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    texture = None
    if not gather_material and context.window_manager.uv_effects_uv_texture and context.mode == "OBJECT":
        image = preview_image(context)
        if image:
            try:
                texture = gpu.texture.from_image(image)
            except (RuntimeError, ValueError):
                pass
    image_shader = gpu.shader.from_builtin("IMAGE") if texture else None

    def lines(points, origin, panel_scale, color):
        if points:
            batch = batch_for_shader(shader, "LINES", {
                "pos": [(origin + (u_coord - min_u) * panel_scale,
                         bottom + (v_coord - min_v) * panel_scale, 0)
                        for u_coord, v_coord in points]
            })
            shader.bind()
            shader.uniform_float("color", color)
            batch.draw(shader)

    gpu.state.blend_set("ALPHA")
    try:
        color = (1.0, 0.56, 0.14, 1.0)
        label = f"UV: {target}" if after else "UV unavailable"
        batch = preview_texture_batch(mesh, source, target, left, bottom, scale,
                                      min_u, min_v, image_shader, batch_for_shader) if image_shader else None
        if batch:
            image_shader.bind()
            image_shader.uniform_sampler("image", texture)
            batch.draw(image_shader)
            label = "Result texture"
        else:
            lines(after, left, scale, (1.0, 0.56, 0.14, 0.4) if selected_edges or selected_points else color)
            collapsed = {first for first, second in zip(after[::2], after[1::2]) if first == second}
            highlight = (0.35, 1.0, 0.75, 1.0)
            lines(selected_edges, left, scale, highlight)
            for points, tint, size in ((collapsed - selected_points, color, 4.0),
                                       (selected_points, highlight, 7.0)):
                if not points:
                    continue
                dots = batch_for_shader(shader, "POINTS", {"pos": [
                    (left + (u - min_u) * scale, bottom + (v - min_v) * scale, 0)
                    for u, v in points
                ]})
                shader.bind()
                shader.uniform_float("color", tint)
                gpu.state.point_size_set(size)
                try:
                    dots.draw(shader)
                finally:
                    gpu.state.point_size_set(1.0)
        blf.size(0, 13)
        blf.position(0, left, bottom + side + 12, 0)
        blf.color(0, *color)
        blf.draw(0, label)
    finally:
        gpu.state.blend_set("NONE")


def uv_curve_route(tree):
    if tree.nodes.get("UVFX Atlas Source"):
        return None
    curves = {node.label: node for node in tree.nodes if node.bl_idname == "ShaderNodeFloatCurve"}
    remap = curves.get("Stretch / Squeeze")
    falloff = curves.get("Soft Offset Falloff")
    if not remap or not falloff or not remap.inputs[1].is_linked:
        return None
    coordinate = remap.inputs[1].links[0].from_socket
    split = coordinate.node
    if split.bl_idname != "ShaderNodeSeparateXYZ" or coordinate.name not in {"X", "Y"}:
        return None
    if not falloff.inputs[1].is_linked or falloff.inputs[1].links[0].from_socket != coordinate:
        return None
    radial = 0 if coordinate.name == "X" else 1
    tangent = 1 - radial
    for link in remap.outputs[0].links:
        combine = link.to_node
        if combine.bl_idname != "ShaderNodeCombineXYZ" or link.to_socket != combine.inputs[radial]:
            continue
        tangent_links = combine.inputs[tangent].links
        if not tangent_links:
            continue
        offset = tangent_links[0].from_node
        if offset.bl_idname == "ShaderNodeMath" and offset.operation == "ADD" and offset.inputs[0].is_linked:
            if offset.inputs[0].links[0].from_socket == split.outputs[tangent]:
                return radial, split, remap, falloff, offset, combine
    return None


class OBJECT_OT_uv_effects_axis(bpy.types.Operator):
    bl_idname = "object.uv_effects_axis"
    bl_label = "曲线轴"
    bl_options = {"UNDO"}

    axis: bpy.props.EnumProperty(items=(("U", "U", "横向"), ("V", "V", "纵向")))

    @classmethod
    def poll(cls, context):
        modifier = active_effect(context)
        return modifier is not None and uv_curve_route(modifier.node_group) is not None

    def execute(self, context):
        modifier = active_effect(context)
        tree = modifier.node_group
        route = uv_curve_route(tree)
        radial = 0 if self.axis == "U" else 1
        if route[0] == radial:
            return {"FINISHED"}
        if tree.users > 1:
            tree = tree.copy()
            modifier.node_group = tree
            route = uv_curve_route(tree)
        _, split, remap, falloff, offset, combine = route
        tangent = 1 - radial
        link = tree.links.new
        link(split.outputs[radial], remap.inputs[1])
        link(split.outputs[radial], falloff.inputs[1])
        link(split.outputs[tangent], offset.inputs[0])
        link(remap.outputs[0], combine.inputs[radial])
        link(offset.outputs[0], combine.inputs[tangent])
        tree.update_tag()
        context.object.update_tag()
        return {"FINISHED"}


class OBJECT_OT_uv_effects_reset(bpy.types.Operator):
    bl_idname = "object.uv_effects_reset"
    bl_label = "Reset UV Transform"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        modifier = active_effect(context)
        if not modifier:
            return {"CANCELLED"}
        parameter_set(modifier, "Remap Strength", 1.0)
        parameter_set(modifier, "Soft Offset", 0.0)
        for node in modifier.node_group.nodes:
            if node.bl_idname == "ShaderNodeFloatCurve":
                curve = node.mapping.curves[0]
                for point in list(curve.points)[1:-1]:
                    curve.points.remove(point)
                curve.points[0].location = (0.0, 0.0)
                curve.points[-1].location = (1.0, 1.0)
                node.mapping.update()
        modifier.node_group.update_tag()
        context.object.update_tag()
        return {"FINISHED"}


_preview_handle = None
_curve_states = {}


def curve_state(tree):
    return tuple(
        (node.name, tuple((tuple(point.location), point.handle_type)
                          for point in node.mapping.curves[0].points))
        for node in tree.nodes if node.bl_idname == "ShaderNodeFloatCurve"
    )


def refresh_live_curves():
    if _slash_session:
        sync_width_editor(bpy.context.window_manager.uvfx_slash_preview)
    current = {}
    for window in bpy.context.window_manager.windows:
        with bpy.context.temp_override(window=window):
            modifier = active_effect(bpy.context)
            if not modifier:
                continue
            tree = modifier.node_group
            key = tree.as_pointer()
            state = current.get(key)
            if state is None:
                state = current[key] = curve_state(tree)
            previous = _curve_states.get(key)
            if previous is not None and previous != state:
                for node in tree.nodes:
                    if node.bl_idname == "ShaderNodeFloatCurve":
                        node.mapping.update()
                tree.update_tag()
                bpy.context.object.update_tag()
                bpy.context.view_layer.update()
                for area in window.screen.areas:
                    if area.type in {"VIEW_3D", "IMAGE_EDITOR"}:
                        area.tag_redraw()
    _curve_states.clear()
    _curve_states.update(current)
    return 1 / 30


def preview_image(context):
    chosen = context.window_manager.uv_effects_image
    if chosen:
        return chosen
    material = context.object.active_material
    if not material or not material.node_tree:
        return None
    images = {node.image for node in material.node_tree.nodes
              if node.type == "TEX_IMAGE" and node.image}
    return next(iter(images)) if len(images) == 1 else None


def build_displacement_group(name):
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    nodes, link = tree.nodes, tree.links.new
    input_node = nodes.new("NodeGroupInput")
    output_node = nodes.new("NodeGroupOutput")
    uv = nodes.new("GeometryNodeInputNamedAttribute")
    uv.name = "Height UV"
    uv.data_type = "FLOAT_VECTOR"
    image = nodes.new("GeometryNodeImageTexture")
    image.name = "Height Image"
    tiling = nodes.new("ShaderNodeVectorMath")
    tiling.name = "Height Tiling"
    tiling.operation = "MULTIPLY"
    link(uv.outputs["Attribute"], tiling.inputs[0])
    link(tiling.outputs["Vector"], image.inputs["Vector"])
    centered = nodes.new("ShaderNodeMath")
    centered.operation = "SUBTRACT"
    centered.inputs[1].default_value = 0.5
    link(image.outputs["Color"], centered.inputs[0])
    strength = nodes.new("ShaderNodeMath")
    strength.name = "Height Strength"
    strength.operation = "MULTIPLY"
    link(centered.outputs[0], strength.inputs[0])
    direction = nodes.new("ShaderNodeVectorMath")
    direction.name = "Height Direction"
    direction.operation = "SCALE"
    nodes.new("GeometryNodeInputNormal").name = "Height Normal"
    link(strength.outputs[0], direction.inputs["Scale"])
    position = nodes.new("GeometryNodeSetPosition")
    link(input_node.outputs["Geometry"], position.inputs["Geometry"])
    link(uv.outputs["Exists"], position.inputs["Selection"])
    link(direction.outputs["Vector"], position.inputs["Offset"])
    link(position.outputs["Geometry"], output_node.inputs["Geometry"])
    return tree


def update_displacement(settings, context):
    effect = active_effect(context)
    if not effect or context.mode != "OBJECT":
        return
    obj = context.object
    name = f"UVFX Displacement Preview {effect.persistent_uid}"
    displacement = obj.modifiers.get(name)
    if not settings.uvfx_displace or not settings.uvfx_height:
        if displacement:
            displacement.show_viewport = False
        return
    if not displacement:
        displacement = obj.modifiers.new(name, "NODES")
        displacement.show_render = False
        displacement.is_active = False
        effect.is_active = True
    if not displacement.node_group or not displacement.node_group.nodes.get("Height Tiling"):
        displacement.node_group = build_displacement_group(name)
    tree = displacement.node_group
    nodes = tree.nodes
    nodes["Height Image"].inputs["Image"].default_value = settings.uvfx_height
    nodes["Height Tiling"].inputs[1].default_value = (*settings.uvfx_height_tiling, 1.0)
    nodes["Height UV"].inputs["Name"].default_value = parameter_get(
        effect, "Source UV" if settings.uvfx_vertex_source else "Output UV"
    )
    nodes["Height Strength"].inputs[1].default_value = settings.uvfx_height_strength
    direction = nodes["Height Direction"].inputs[0]
    for link in list(direction.links):
        tree.links.remove(link)
    if settings.uvfx_direction == "NORMAL":
        tree.links.new(nodes["Height Normal"].outputs[0], direction)
    else:
        direction.default_value = tuple(float(axis == settings.uvfx_direction) for axis in ("X", "Y", "Z"))
    displacement.show_viewport = True
    tree.update_tag()
    obj.update_tag()


def configure_distortion(tree, transform, texture, settings):
    nodes = tree.nodes
    flow = nodes.get("UVFX Flow Map")
    if not settings.uvfx_distort or not settings.uvfx_flow:
        tree.links.new(transform.outputs["Vector"], texture.inputs["Vector"])
        return
    if not flow:
        flow = nodes.new("ShaderNodeTexImage")
        flow.name = "UVFX Flow Map"
        tree.links.new(transform.outputs["Vector"], flow.inputs["Vector"])
        separate = nodes.new("ShaderNodeSeparateColor")
        tree.links.new(flow.outputs["Color"], separate.inputs[0])
        combine = nodes.new("ShaderNodeCombineXYZ")
        tree.links.new(separate.outputs["Red"], combine.inputs["X"])
        tree.links.new(separate.outputs["Green"], combine.inputs["Y"])
        center = nodes.new("ShaderNodeVectorMath")
        center.operation = "SUBTRACT"
        center.inputs[1].default_value = (0.5, 0.5, 0)
        tree.links.new(combine.outputs[0], center.inputs[0])
        strength = nodes.new("ShaderNodeVectorMath")
        strength.name = "UVFX Flow Strength"
        strength.operation = "SCALE"
        tree.links.new(center.outputs[0], strength.inputs[0])
        add = nodes.new("ShaderNodeVectorMath")
        add.name = "UVFX Flow UV"
        add.operation = "ADD"
        tree.links.new(transform.outputs["Vector"], add.inputs[0])
        tree.links.new(strength.outputs[0], add.inputs[1])
    flow.image = settings.uvfx_flow
    tiling = nodes.get("UVFX Flow Tiling")
    if not tiling:
        tiling = nodes.new("ShaderNodeVectorMath")
        tiling.name = "UVFX Flow Tiling"
        tiling.operation = "MULTIPLY"
        uv = next(node for node in nodes if node.type == "UVMAP")
        tree.links.new(uv.outputs["UV"], tiling.inputs[0])
        tree.links.new(tiling.outputs["Vector"], flow.inputs["Vector"])
    tiling.inputs[1].default_value = (*settings.uvfx_flow_tiling, 1.0)
    nodes["UVFX Flow Strength"].inputs["Scale"].default_value = settings.uvfx_flow_strength
    tree.links.new(nodes["UVFX Flow UV"].outputs[0], texture.inputs["Vector"])


_glow_viewports = {}


def restore_glow_viewports():
    for space, previous in _glow_viewports.values():
        try:
            space.shading.use_compositor = previous
        except ReferenceError:
            pass
    _glow_viewports.clear()


_glow_preview_links = {}


def scene_compositor_tree(scene):
    if hasattr(scene, "compositing_node_group"):
        return scene.compositing_node_group
    return scene.node_tree if scene.use_nodes else None


def remove_legacy_glow_preview(scene, tree):
    glare = tree.nodes.get("UVFX Glow")
    composite = next((node for node in tree.nodes if node.bl_idname == "CompositorNodeComposite"), None)
    saved = _glow_preview_links.pop(scene.as_pointer(), None)
    if composite is not None:
        for link in list(composite.inputs["Image"].links):
            tree.links.remove(link)
    if glare is not None:
        for link in list(glare.inputs["Image"].links):
            tree.links.remove(link)
        for link in list(glare.outputs["Image"].links):
            tree.links.remove(link)
        tree.nodes.remove(glare)
    if composite is not None:
        restored = False
        for node_name, socket_name in saved or ():
            node = tree.nodes.get(node_name)
            if node is not None and socket_name in node.outputs:
                tree.links.new(node.outputs[socket_name], composite.inputs["Image"])
                restored = True
        if not restored:
            layers = next((node for node in tree.nodes if node.bl_idname == "CompositorNodeRLayers"), None)
            if layers is not None:
                tree.links.new(layers.outputs["Image"], composite.inputs["Image"])
    if tree.get("uvfx_glow_preview"):
        del tree["uvfx_glow_preview"]
    scene.use_nodes = False


def update_glow(settings, context):
    scene = context.scene
    if hasattr(scene, "compositing_node_group"):
        tree = scene.compositing_node_group
        owned = tree and tree.get("uvfx_glow_preview")
        if not settings.uvfx_glow:
            if owned:
                scene.compositing_node_group = None
                if tree.users == 0:
                    bpy.data.node_groups.remove(tree)
            restore_glow_viewports()
            return
        if tree and not owned:
            return
        if not tree:
            tree = bpy.data.node_groups.new("UVFX Glow Preview", "CompositorNodeTree")
            tree["uvfx_glow_preview"] = True
            tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
            layers = tree.nodes.new("CompositorNodeRLayers")
            glare = tree.nodes.new("CompositorNodeGlare")
            glare.name = "UVFX Glow"
            glare.inputs["Type"].default_value = "Fog Glow"
            output = tree.nodes.new("NodeGroupOutput")
            tree.links.new(layers.outputs["Image"], glare.inputs["Image"])
            tree.links.new(glare.outputs["Image"], output.inputs["Image"])
            scene.compositing_node_group = tree
        glare = tree.nodes["UVFX Glow"]
        glare.inputs["Threshold"].default_value = settings.uvfx_glow_threshold
        glare.inputs["Strength"].default_value = settings.uvfx_glow_strength
        glare.inputs["Tint"].default_value = (*settings.uvfx_glow_color, 1.0)
    else:
        # Blender 4.5 LTS uses scene.use_nodes / scene.node_tree and a Composite output node.
        tree = scene.node_tree if scene.use_nodes else None
        owned = bool(tree and tree.get("uvfx_glow_preview"))
        if not settings.uvfx_glow:
            if owned:
                remove_legacy_glow_preview(scene, tree)
            restore_glow_viewports()
            return
        if tree and not owned:
            return
        if not tree:
            scene.use_nodes = True
            tree = scene.node_tree
            if tree is None:
                return
        if tree.get("uvfx_glow_preview"):
            glare = tree.nodes.get("UVFX Glow")
            if glare is None:
                return
        else:
            tree["uvfx_glow_preview"] = True
            composite = next((node for node in tree.nodes if node.bl_idname == "CompositorNodeComposite"), None)
            if composite is None:
                composite = tree.nodes.new("CompositorNodeComposite")
                composite.name = "Composite"
            existing = list(composite.inputs["Image"].links)
            _glow_preview_links[scene.as_pointer()] = [
                (link.from_node.name, link.from_socket.name) for link in existing
            ]
            sources = [link.from_socket for link in existing]
            for link in existing:
                tree.links.remove(link)
            glare = tree.nodes.new("CompositorNodeGlare")
            glare.name = "UVFX Glow"
            glare.location = (composite.location.x - 240.0, composite.location.y)
            if "Type" in glare.inputs:
                glare.inputs["Type"].default_value = "Fog Glow"
            elif hasattr(glare, "glare_type"):
                glare.glare_type = "FOG_GLOW"
            if not sources:
                layers = next((node for node in tree.nodes if node.bl_idname == "CompositorNodeRLayers"), None)
                if layers is not None:
                    sources = [layers.outputs["Image"]]
            for source in sources:
                tree.links.new(source, glare.inputs["Image"])
            tree.links.new(glare.outputs["Image"], composite.inputs["Image"])
        glare.inputs["Threshold"].default_value = settings.uvfx_glow_threshold
        glare.inputs["Strength"].default_value = settings.uvfx_glow_strength
        if "Tint" in glare.inputs:
            glare.inputs["Tint"].default_value = (*settings.uvfx_glow_color, 1.0)
    if context.area and context.area.type == "VIEW_3D":
        shading = context.space_data.shading
        space = context.space_data
        _glow_viewports.setdefault(space.as_pointer(), (space, shading.use_compositor))
        shading.use_compositor = "ALWAYS"
        context.area.tag_redraw()


def update_vertex_alpha(settings, context):
    obj = context.object
    if not obj or obj.type != "MESH" or obj.mode != "EDIT":
        return
    import bmesh

    mesh = obj.data
    editable = bmesh.from_edit_mesh(mesh)
    if not any(vertex.select and not vertex.hide for vertex in editable.verts):
        return
    layer = editable.verts.layers.float_color.get("UVFX Color")
    if not layer:
        layer = editable.verts.layers.float_color.new("UVFX Color")
        for vertex in editable.verts:
            vertex[layer] = (1.0, 1.0, 1.0, 1.0)
    for vertex in editable.verts:
        if vertex.select and not vertex.hide:
            red, green, blue, _ = vertex[layer]
            vertex[layer] = (red, green, blue, settings.uvfx_selected_alpha)
    bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
    modifier = active_effect(context)
    if modifier:
        preview = modifier.node_group.nodes.get("UV Effects Texture Preview")
        material = preview.inputs["Material"].default_value if preview else None
        if material and material.node_tree:
            configure_texture_transform(material, settings)
    if context.area:
        context.area.tag_redraw()


def configure_texture_transform(material, settings):
    tree = material.node_tree
    nodes = tree.nodes
    uv = next(node for node in nodes if node.type == "UVMAP")
    texture = next(node for node in nodes if node.type == "TEX_IMAGE")
    texture.extension = settings.uv_effects_wrap
    emission = next((node for node in nodes if node.type == "EMISSION"), None)
    if emission:
        emission.inputs["Strength"].default_value = 1.0
        color = texture.outputs["Color"]
        if settings.uvfx_color_remap:
            ramp = nodes.get("UVFX Color Remap")
            if not ramp:
                ramp = nodes.new("ShaderNodeValToRGB")
                ramp.name = "UVFX Color Remap"
                tree.links.new(color, ramp.inputs["Fac"])
            if not ramp.get("uvfx_editable_ramp"):
                ramp.color_ramp.elements[0].color = (*settings.uvfx_color_dark, 1.0)
                ramp.color_ramp.elements[1].color = (*settings.uvfx_color_light, 1.0)
                ramp["uvfx_editable_ramp"] = True
            color = ramp.outputs["Color"]
        tree.links.new(color, emission.inputs["Color"])
        output = next(node for node in nodes if node.type == "OUTPUT_MATERIAL" and node.is_active_output)
        surface = emission.outputs["Emission"]
        if settings.uvfx_transparency != "OPAQUE" or settings.uvfx_vertex_alpha:
            mix = nodes.get("UVFX Transparency")
            if not mix:
                mix = nodes.new("ShaderNodeMixShader")
                mix.name = "UVFX Transparency"
                transparent = nodes.new("ShaderNodeBsdfTransparent")
                tree.links.new(transparent.outputs[0], mix.inputs[1])
                tree.links.new(surface, mix.inputs[2])
            mode = settings.uvfx_transparency
            mask = texture.outputs["Alpha" if mode == "ALPHA" else "Color"] if mode != "OPAQUE" else None
            if settings.uvfx_vertex_alpha:
                attribute = nodes.get("UVFX Vertex Alpha")
                if not attribute:
                    attribute = nodes.new("ShaderNodeVertexColor")
                    attribute.name = "UVFX Vertex Alpha"
                    attribute.layer_name = "UVFX Color"
                if mask:
                    multiply = nodes.get("UVFX Combined Alpha")
                    if not multiply:
                        multiply = nodes.new("ShaderNodeMath")
                        multiply.name = "UVFX Combined Alpha"
                        multiply.operation = "MULTIPLY"
                    tree.links.new(attribute.outputs["Alpha"], multiply.inputs[0])
                    tree.links.new(mask, multiply.inputs[1])
                    mask = multiply.outputs[0]
                else:
                    mask = attribute.outputs["Alpha"]
            tree.links.new(mask, mix.inputs[0])
            surface = mix.outputs[0]
        tree.links.new(surface, output.inputs["Surface"])
    transform = nodes.get("UV Effects Tiling Offset")
    if not transform:
        transform = nodes.new("ShaderNodeVectorMath")
        transform.name = "UV Effects Tiling Offset"
        transform.operation = "MULTIPLY_ADD"
        tree.links.new(uv.outputs["UV"], transform.inputs[0])
        tree.links.new(transform.outputs["Vector"], texture.inputs["Vector"])
    transform.inputs[1].default_value = (*settings.uv_effects_tiling, 1.0)
    transform.inputs[2].default_value = (*settings.uv_effects_offset, 0.0)
    rotation = nodes.get("UV Effects Rotation")
    if not rotation:
        rotation = nodes.new("ShaderNodeVectorRotate")
        rotation.name = "UV Effects Rotation"
        rotation.rotation_type = "Z_AXIS"
        rotation.inputs["Center"].default_value = (0.5, 0.5, 0.0)
        tree.links.new(uv.outputs["UV"], rotation.inputs["Vector"])
        tree.links.new(rotation.outputs["Vector"], transform.inputs[0])
    rotation.inputs["Angle"].default_value = settings.uv_effects_rotation
    configure_distortion(tree, transform, texture, settings)


def update_texture_transform(settings, context):
    modifier = active_effect(context)
    if not modifier or context.mode not in {"OBJECT", "EDIT_MESH"}:
        return
    preview = modifier.node_group.nodes.get("UV Effects Texture Preview")
    if not preview or not preview.inputs["Selection"].default_value:
        if context.mode == "OBJECT" and preview_image(context):
            bpy.ops.object.uv_effects_texture(mode="OUTPUT")
        return
    material = preview.inputs["Material"].default_value
    if material and material.node_tree:
        configure_texture_transform(material, settings)
        if context.area:
            context.area.tag_redraw()


def update_preview_image(settings, context):
    modifier = active_effect(context)
    if not modifier or not settings.uv_effects_image or context.mode != "OBJECT":
        return
    preview = modifier.node_group.nodes.get("UV Effects Texture Preview")
    if not preview or not preview.inputs["Selection"].default_value:
        bpy.ops.object.uv_effects_texture(mode="OUTPUT")
        return
    material = preview.inputs["Material"].default_value
    if not material or not material.node_tree:
        return
    uv_node = next((node for node in material.node_tree.nodes if node.type == "UVMAP"), None)
    mode = preview.get("uv_effects_preview_mode")
    if mode not in {"SOURCE", "OUTPUT"}:
        mode = "OUTPUT" if uv_node and uv_node.uv_map == parameter_get(modifier, "Output UV") else "SOURCE"
    bpy.ops.object.uv_effects_texture(mode=mode)


class OBJECT_OT_uv_effects_texture(bpy.types.Operator):
    bl_idname = "object.uv_effects_texture"
    bl_label = "Preview Texture on Model"
    bl_options = {"REGISTER", "UNDO"}

    mode: bpy.props.EnumProperty(items=(
        ("SOURCE", "Source", ""), ("OUTPUT", "Output", ""), ("OFF", "Off", ""),
    ))

    def execute(self, context):
        modifier = active_effect(context)
        if not modifier or context.mode != "OBJECT":
            return {"CANCELLED"}
        tree = modifier.node_group
        image = preview_image(context) if self.mode != "OFF" else None
        uv_name = ""
        if self.mode != "OFF":
            if not image:
                self.report({"WARNING"}, "请先选择一张预览贴图")
                return {"CANCELLED"}
            uv_name = parameter_get(modifier, "Source UV" if self.mode == "SOURCE" else "Output UV")
            mesh = context.object.evaluated_get(context.evaluated_depsgraph_get()).data
            if not mesh.uv_layers.get(uv_name):
                self.report({"WARNING"}, "找不到预览所需的 UV 图层")
                return {"CANCELLED"}
        if tree.users > 1:
            tree = tree.copy()
            modifier.node_group = tree
            preview_obj = slash_preview_for(context.object)
            preview_modifier = preview_obj.modifiers.get(modifier.name) if preview_obj else None
            if preview_modifier:
                preview_modifier.node_group = tree
        preview = tree.nodes.get("UV Effects Texture Preview")
        if self.mode == "OFF" and not preview:
            return {"FINISHED"}
        if not preview:
            output = next(node for node in tree.nodes if node.type == "GROUP_OUTPUT" and node.is_active_output)
            geometry = output.inputs["Geometry"]
            upstream = geometry.links[0].from_socket
            preview = tree.nodes.new("GeometryNodeSetMaterial")
            preview.name = "UV Effects Texture Preview"
            preview.location = (output.location.x, output.location.y - 200)
            tree.links.new(upstream, preview.inputs["Geometry"])
            tree.links.new(preview.outputs["Geometry"], geometry)
        preview.inputs["Selection"].default_value = self.mode != "OFF"
        if self.mode != "OFF":
            modifier.show_in_editmode = True
        preview["uv_effects_preview_mode"] = self.mode
        if self.mode != "OFF":
            slot = preview.inputs["Material"]
            material = slot.default_value
            if not material or material.users > 1:
                material = material.copy() if material else bpy.data.materials.new("UV Effects · Texture Preview")
                if not material.node_tree:
                    material.use_nodes = True
                slot.default_value = material
            nodes = material.node_tree.nodes
            uv = next((node for node in nodes if node.type == "UVMAP"), None)
            if not uv:
                nodes.clear()
                uv = nodes.new("ShaderNodeUVMap")
                nodes.new("ShaderNodeTexImage")
                nodes.new("ShaderNodeEmission")
                nodes.new("ShaderNodeOutputMaterial")
            uv.uv_map = uv_name
            texture = next(node for node in nodes if node.type == "TEX_IMAGE" and node.name != "UVFX Flow Map")
            texture.image = image
            configure_texture_transform(material, context.window_manager)
            if context.area and context.area.type == "VIEW_3D":
                context.space_data.shading.type = "MATERIAL"
        tree.update_tag()
        context.object.update_tag()
        return {"FINISHED"}


class OBJECT_OT_uv_effects_rotate(bpy.types.Operator):
    bl_idname = "object.uv_effects_rotate"
    bl_label = "Rotate Preview UV"
    bl_options = {"UNDO"}

    quarter_turn: bpy.props.IntProperty(default=0, min=-1, max=1)

    def execute(self, context):
        settings = context.window_manager
        angle = settings.uv_effects_rotation
        settings.uv_effects_rotation = (
            math.remainder(angle + self.quarter_turn * math.pi / 2, math.tau)
            if self.quarter_turn else 0.0
        )
        return {"FINISHED"}


def ui_panel(layout, key, default_closed=True):
    if hasattr(layout, "panel"):
        return layout.panel(key, default_closed=default_closed)
    box = layout.box()
    return box, box


class VIEW3D_PT_uv_effects(bpy.types.Panel):
    bl_label = "UV 编辑"
    bl_order = 20
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"

    def draw(self, context):
        layout = self.layout
        layout.operator(OBJECT_OT_uv_effects_add.bl_idname, text="添加 UV 特效修改器", icon="ADD")
        modifier = active_effect(context)
        if not modifier:
            layout.label(text="选择模型并添加修改器")
            return
        channels = layout.box()
        channels.prop(context.window_manager, "uvfx_seams", text="标出 UV 接缝")
        effect = active_effect(context)
        if context.window_manager.uvfx_seams and effect:
            channels.label(text="粉色：原始 UV 断边，不代表纹理一定断开")
            if context.window_manager.uv_effects_wrap == "EXTEND":
                channels.label(text="环片周向跨 0–1 时，Clamp 会拉伸边缘", icon="INFO")
        channels.label(text=modifier.name, icon="MOD_UVPROJECT")
        maps = channels.row()
        owner, path = parameter_path(modifier, "Source UV")
        maps.prop_search(owner, path, context.object.data, "uv_layers", text="输入")
        owner, path = parameter_path(modifier, "Output UV")
        maps.prop(owner, path, text="输出")
        route = uv_curve_route(modifier.node_group)
        if route is not None:
            axes = channels.row(align=True)
            axes.label(text="曲线轴")
            for index, axis in enumerate(("U", "V")):
                axes.operator(OBJECT_OT_uv_effects_axis.bl_idname, text=axis, depress=index == route[0]).axis = axis
        comparison = channels.row(align=True)
        comparison.prop(context.window_manager, "uv_effects_preview", text="结果 UV 预览")
        image_toggle = comparison.row(align=True)
        image_toggle.enabled = context.window_manager.uv_effects_preview
        image_toggle.prop(context.window_manager, "uv_effects_uv_texture", text="显示贴图")
        if parameter_get(modifier, "Source UV") == parameter_get(modifier, "Output UV"):
            channels.label(text="输入和输出同名，将覆盖计算结果", icon="ERROR")
        texture = layout.box()
        texture.label(text="模型贴图预览", icon="IMAGE_DATA")
        fields = texture.split(factor=0.63)
        transforms = fields.column(align=True)
        for prop_name, label in (("uv_effects_tiling", "Tiling"),
                                 ("uv_effects_offset", "Offset")):
            row = transforms.row(align=True)
            row.label(text=label)
            row.prop(context.window_manager, prop_name, index=0, text="X")
            row.prop(context.window_manager, prop_name, index=1, text="Y")
        fields.column().prop(context.window_manager, "uv_effects_image", text="")
        texture.prop(context.window_manager, "uv_effects_wrap", text="Wrap")
        rotation = texture.split(factor=0.47)
        rotation.prop(context.window_manager, "uv_effects_rotation", text="旋转")
        turns = rotation.row(align=True)
        for step, label, icon in ((-1, "90°", "LOOP_BACK"), (0, "归零", "NONE"), (1, "90°", "LOOP_FORWARDS")):
            turns.operator(OBJECT_OT_uv_effects_rotate.bl_idname, text=label, icon=icon).quarter_turn = step
        if not preview_image(context):
            texture.label(text="请选择预览贴图", icon="INFO")
        preview = modifier.node_group.nodes.get("UV Effects Texture Preview")
        mode = "OFF"
        if preview and preview.inputs["Selection"].default_value:
            mode = preview.get("uv_effects_preview_mode")
            if not mode:
                material = preview.inputs["Material"].default_value
                uv_node = next((node for node in material.node_tree.nodes if node.type == "UVMAP"), None) if material and material.node_tree else None
                mode = "OUTPUT" if uv_node and uv_node.uv_map == parameter_get(modifier, "Output UV") else "SOURCE"
        controls = texture.row(align=True)
        controls.enabled = context.mode == "OBJECT"
        for choice, label in (("OUTPUT", "结果 UV"), ("SOURCE", "原始 UV"), ("OFF", "原材质")):
            controls.operator(OBJECT_OT_uv_effects_texture.bl_idname, text=label,
                              depress=mode == choice).mode = choice
        colors = texture.row(align=True)
        colors.prop(context.window_manager, "uvfx_color_remap", text="颜色映射")
        if context.window_manager.uvfx_color_remap:
            material = preview.inputs["Material"].default_value if preview else None
            ramp = material.node_tree.nodes.get("UVFX Color Remap") if material and material.node_tree else None
            if ramp:
                texture.template_color_ramp(ramp, "color_ramp", expand=True)
            else:
                texture.label(text="开启结果 UV 预览以编辑渐变", icon="INFO")
        texture.prop(context.window_manager, "uvfx_transparency", text="透明")
        layout.label(text="效果预览")
        settings = context.window_manager

        header, body = ui_panel(layout, "uvfx_displacement", default_closed=True)
        header.prop(settings, "uvfx_displace")
        if body is not None:
            fields = body.column(align=True)
            fields.enabled = settings.uvfx_displace
            fields.prop(settings, "uvfx_height", text="灰度高度图")
            tiling = fields.row(align=True)
            tiling.label(text="Tiling")
            tiling.prop(settings, "uvfx_height_tiling", index=0, text="X")
            tiling.prop(settings, "uvfx_height_tiling", index=1, text="Y")
            fields.prop(settings, "uvfx_height_strength")
            fields.prop(settings, "uvfx_direction")
            fields.prop(settings, "uvfx_vertex_source")
        header, body = ui_panel(layout, "uvfx_distortion", default_closed=True)
        header.prop(settings, "uvfx_distort")
        if body is not None:
            fields = body.column(align=True)
            fields.enabled = settings.uvfx_distort
            fields.prop(settings, "uvfx_flow", text="RG 流向图")
            tiling = fields.row(align=True)
            tiling.label(text="Tiling")
            tiling.prop(settings, "uvfx_flow_tiling", index=0, text="X")
            tiling.prop(settings, "uvfx_flow_tiling", index=1, text="Y")
            fields.prop(settings, "uvfx_flow_strength")
        header, body = ui_panel(layout, "uvfx_bloom", default_closed=True)
        compositor = scene_compositor_tree(context.scene)
        if compositor and not compositor.get("uvfx_glow_preview"):
            header.label(text="辉光")
            if body is not None:
                body.label(text="当前场景有合成节点，不会覆盖", icon="INFO")
        else:
            header.prop(settings, "uvfx_glow")
            if body is not None:
                fields = body.column(align=True)
                fields.enabled = settings.uvfx_glow
                fields.prop(settings, "uvfx_glow_threshold")
                fields.prop(settings, "uvfx_glow_strength")
                fields.prop(settings, "uvfx_glow_color", text="辉光色")
                fields.label(text="场景级效果，测试后请关闭", icon="INFO")
        for title, name, label in (
            ("拉伸 / 挤压", "Remap Strength", "Stretch / Squeeze"),
            ("软偏移", "Soft Offset", "Soft Offset Falloff"),
        ):
            header, section = ui_panel(layout, name, default_closed=True)
            header.label(text=title)
            if section is None:
                continue
            owner, path = parameter_path(modifier, name)
            section.prop(owner, path, text="强度")
            curve = next(node for node in modifier.node_group.nodes if node.label == label)
            section.template_curve_mapping(curve, "mapping")
        layout.operator(OBJECT_OT_uv_effects_reset.bl_idname, text="重置曲线与强度")


def draw_uvfx_mesh_stats(layout, vertices, polygons, triangles):
    stats = layout.box()
    row = stats.row(align=True)
    row.label(text=f"顶点 {vertices:,}")
    row.label(text=f"面 {polygons:,}")
    row.label(text=f"Unity 三角面 {triangles:,}")
    stats.label(text="基础网格三角化，不含导出修改器", icon="INFO")


def strip_mesh_counts(segments, rows, closed=False, center=False):
    columns = segments if closed else segments + 1
    vertices = columns * rows + 1 if center else columns * (rows + 1)
    polygons = segments * rows
    triangles = polygons * 2 - (segments if center else 0)
    return vertices, polygons, triangles


class OBJECT_OT_uvfx_mesh(bpy.types.Operator):
    bl_idname = "object.uvfx_mesh"
    bl_label = "特效网格"
    bl_options = {"REGISTER", "UNDO"}

    edit_existing: bpy.props.BoolProperty(options={"HIDDEN", "SKIP_SAVE"})
    shape: bpy.props.EnumProperty(items=(("RING", "环片", ""), ("STRIP", "条带", "")))
    ribbon_cross: bpy.props.BoolProperty(name="十字面片", description="沿中心线增加一片垂直面，共用 UV")

    def get_length(self):
        return self.get("length_value", 1.0)

    def set_length(self, value):
        minimum = self.inner_radius + 0.001 if self.shape == "RING" else 0.001
        self["length_value"] = max(minimum, value)

    def get_inner_radius(self):
        return min(self.get("inner_radius_value", 0.65), max(0.0, self.length - 0.001))

    def set_inner_radius(self, value):
        self["inner_radius_value"] = min(max(0.0, value), max(0.0, self.length - 0.001))

    length: bpy.props.FloatProperty(name="长度 / 外半径", min=0.001, step=1,
                                    get=get_length, set=set_length)
    inner_radius: bpy.props.FloatProperty(name="内半径", min=0.0, step=1,
                                          get=get_inner_radius, set=set_inner_radius)
    width: bpy.props.FloatProperty(name="宽度", default=0.35, min=0.001, step=1)
    arc: bpy.props.FloatProperty(name="弧度", subtype="ANGLE", default=math.tau, min=0.001, max=math.tau)
    segments: bpy.props.IntProperty(name="长度分段", default=48, min=3, max=512)
    rows: bpy.props.IntProperty(name="宽度分段", default=8, min=1, max=128)

    def invoke(self, context, event):
        if context.mode != "OBJECT":
            return {"CANCELLED"}
        if self.edit_existing:
            obj = context.object
            values = obj.get("uvfx_mesh") if obj and obj.type == "MESH" else None
            if not values:
                self.report({"WARNING"}, "请先选中插件生成的环片或条带")
                return {"CANCELLED"}
            self.ribbon_cross = values.get("ribbon_cross", False)
            self.shape = values["shape"]
            self.inner_radius = 0.0
            self.length = values["length"]
            for field in ("width", "arc", "segments", "rows"):
                setattr(self, field, values[field])
            self.inner_radius = values.get("inner_radius", self.length - self.width)
            self._preview_object = obj
            self._original_mesh = obj.data
        return context.window_manager.invoke_props_dialog(self)

    def restore_preview(self):
        obj = getattr(self, "_preview_object", None)
        original = getattr(self, "_original_mesh", None)
        temporary = getattr(self, "_temporary_mesh", None)
        if obj is None or original is None:
            return None
        try:
            if temporary is not None and obj.data == temporary:
                obj.data = original
            elif obj.data != original:
                return None
        except ReferenceError:
            return None
        if temporary is not None and not temporary.users:
            bpy.data.meshes.remove(temporary)
        self._temporary_mesh = None
        return obj

    def end_preview(self):
        obj = self.restore_preview()
        self._preview_object = self._original_mesh = self._temporary_mesh = None
        return obj

    def check(self, context):
        obj = self.restore_preview()
        if obj is None:
            return True
        mesh = self.build_mesh(context, obj)
        for material in self._original_mesh.materials:
            mesh.materials.append(material)
        obj.data = mesh
        self._temporary_mesh = mesh
        if context.area:
            context.area.tag_redraw()
        return True

    def cancel(self, context):
        self.end_preview()

    def draw(self, context):
        self.layout.prop(self, "shape", expand=True)
        self.layout.prop(self, "length", text="外半径" if self.shape == "RING" else "长度")
        self.layout.prop(self, "inner_radius" if self.shape == "RING" else "width")
        if self.shape == "RING":
            self.layout.prop(self, "arc")
        row = self.layout.row(align=True)
        row.prop(self, "segments")
        row.prop(self, "rows")
        ring = self.shape == "RING"
        closed = ring and abs(self.arc - math.tau) < 1e-5
        counts = strip_mesh_counts(self.segments, self.rows, closed, ring and self.inner_radius == 0.0)
        self.layout.prop(self, "ribbon_cross")
        if self.ribbon_cross:
            extra = strip_mesh_counts(self.segments, self.rows, closed)
            counts = tuple(x + y for x, y in zip(counts, extra))
        draw_uvfx_mesh_stats(self.layout, *counts)

    def build_mesh(self, context, obj):
        ring = self.shape == "RING"
        closed = ring and abs(self.arc - math.tau) < 1e-5
        stride = self.rows + 1
        vertices, faces, uvs = [], [], []
        for column in range(self.segments if closed else self.segments + 1):
            u_coord = column / self.segments
            angle = self.arc * u_coord
            for row in range(stride):
                v_coord = row / self.rows
                if ring:
                    radius = self.inner_radius + (self.length - self.inner_radius) * v_coord
                    vertices.append((radius * math.cos(angle), radius * math.sin(angle), 0))
                else:
                    vertices.append(((u_coord - 0.5) * self.length, (v_coord - 0.5) * self.width, 0))
        for column in range(self.segments):
            following = (column + 1) % (self.segments if closed else self.segments + 1)
            for row in range(self.rows):
                first = column * stride + row
                second = following * stride + row
                corners = (first, second, second + 1, first + 1)
                coords = ((column / self.segments, row / self.rows),
                          ((column + 1) / self.segments, row / self.rows),
                          ((column + 1) / self.segments, (row + 1) / self.rows),
                          (column / self.segments, (row + 1) / self.rows))
                if ring and self.inner_radius == 0.0 and row == 0:
                    corners = (0, second + 1, first + 1)
                    coords = (coords[0], coords[2], coords[3])
                faces.append(corners[::-1] if ring else corners)
                uvs.extend(coords[::-1] if ring else coords)
        mesh = bpy.data.meshes.new("UVFX Ring" if ring else "UVFX Strip")
        if ring and self.inner_radius == 0.0:
            indices = {index: index - max(0, (index - 1) // stride)
                       for index in range(len(vertices)) if index == 0 or index % stride}
            faces = [tuple(indices[index] for index in face) for face in faces]
            vertices = [vertex for index, vertex in enumerate(vertices) if index in indices]
        second_start = len(vertices)
        if self.ribbon_cross:
            columns = self.segments if closed else self.segments + 1
            middle = (self.inner_radius + self.length) / 2
            width = self.length - self.inner_radius if ring else self.width
            for column in range(columns):
                u = column / self.segments
                x, y = ((middle * math.cos(self.arc * u), middle * math.sin(self.arc * u))
                        if ring else ((u - 0.5) * self.length, 0))
                for row in range(stride):
                    vertices.append((x, y, width * (row / self.rows - 0.5)))
            for column in range(self.segments):
                for row in range(self.rows):
                    i = second_start + column * stride + row
                    j = second_start + (column + 1) % columns * stride + row
                    faces.append((i, j, j + 1, i + 1))
                    uvs.extend(((column + du) / self.segments, (row + dv) / self.rows)
                               for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)))
        mesh.from_pydata(vertices, [], faces)
        previous = obj.data if obj else None
        effect = active_effect(context) if obj else None
        source = parameter_get(effect, "Source UV") if effect else (
            previous.uv_layers.active.name if previous and previous.uv_layers.active else "UVMap"
        )
        layer = mesh.uv_layers.new(name=source or "UVMap")
        layer.uv.foreach_set("vector", [value for coord in uvs for value in coord])
        if closed:
            for edge in mesh.edges:
                edge.use_seam = any(all(start <= v < start + stride for v in edge.vertices)
                                    for start in (0, second_start))
        return mesh

    def execute(self, context):
        had_preview = getattr(self, "_preview_object", None) is not None
        preview_obj = self.end_preview()
        if had_preview and preview_obj is None:
            self.report({"WARNING"}, "预览对象已变化，请重新打开重设尺寸")
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            return {"CANCELLED"}
        obj = (preview_obj or context.object) if self.edit_existing else None
        if self.edit_existing and (not obj or not obj.get("uvfx_mesh")):
            return {"CANCELLED"}
        previous = obj.data if obj else None
        mesh = self.build_mesh(context, obj)
        if obj:
            for material in previous.materials:
                mesh.materials.append(material)
            obj.data = mesh
            if previous.users == 0:
                bpy.data.meshes.remove(previous)
        else:
            obj = bpy.data.objects.new(mesh.name, mesh)
            context.collection.objects.link(obj)
            obj.location = context.scene.cursor.location
            for selected in context.selected_objects:
                selected.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
            axis = "V" if self.shape == "RING" else "U"
            add_modifier(obj, mesh.uv_layers.active.name, "UV_Effects", axis)
        obj["uvfx_mesh"] = {field: getattr(self, field) for field in
                           ("shape", "length", "width", "inner_radius", "arc", "segments", "rows", "ribbon_cross")}
        return {"FINISHED"}


def uv_seam_edges(mesh, name):
    layer = mesh.uv_layers.get(name)
    if not layer:
        return []
    pairs, seams = {}, set()
    uv = layer.uv
    for polygon in mesh.polygons:
        start, total = polygon.loop_start, polygon.loop_total
        for offset in range(total):
            loop = mesh.loops[start + offset]
            following = mesh.loops[start + (offset + 1) % total]
            edge = mesh.edges[loop.edge_index]
            coords = (uv[loop.index].vector.copy(), uv[following.index].vector.copy())
            if loop.vertex_index != edge.vertices[0]:
                coords = coords[::-1]
            previous = pairs.setdefault(edge.index, coords)
            if any((first - second).length_squared > 1e-10 for first, second in zip(previous, coords)):
                seams.add(edge.index)
    return [mesh.vertices[vertex].co for index in seams for vertex in mesh.edges[index].vertices]


def draw_colored_lines(points, width, color, viewport):
    import gpu
    from gpu_extras.batch import batch_for_shader

    if bpy.app.version >= (5, 0, 0):
        shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
        batch = batch_for_shader(shader, "LINES", {"pos": points})
        shader.bind()
        shader.uniform_float("viewportSize", viewport)
        shader.uniform_float("lineWidth", width)
        shader.uniform_float("color", color)
    else:
        shader = gpu.shader.from_builtin("POLYLINE_FLAT_COLOR")
        batch = batch_for_shader(shader, "LINES", {"pos": points, "color": [color] * len(points)})
        shader.bind()
        shader.uniform_float("viewportSize", viewport)
        shader.uniform_float("lineWidth", width)
    batch.draw(shader)


def draw_uv_seams():
    context = bpy.context
    if not context.window_manager.uvfx_seams or context.mode != "OBJECT":
        return
    effect = active_effect(context)
    if not effect:
        return
    obj = context.object
    mesh = obj.evaluated_get(context.evaluated_depsgraph_get()).data
    points = uv_seam_edges(mesh, parameter_get(effect, "Source UV"))
    if not points:
        return
    draw_colored_lines([obj.matrix_world @ point for point in points], 3.0,
                       (1.0, 0.22, 0.68, 1.0), (context.region.width, context.region.height))


_SLASH_FIELDS = ("style", "arc_custom", "arc_offsets", "arc_path", "radius", "arc", "length", "rise", "segments", "rows",
                 "width_mode", "width_scale", "width_data",
                 "head_width", "middle_width", "tail_width", "thickness", "jaggedness", "seed",
                 "detail_seed", "main_bends", "lock_main", "height", "base_radius", "waist_radius",
                 "top_radius", "turns", "funnel_twist", "ribbon_width", "ribbon_tilt", "ribbon_cross",
                 "gather_count", "gather_variation", "gather_direction", "gather_width_variation",
                 "gather_bake_phase", "gather_keep_material", "gather_atlas", "gather_atlas_axis",
                 "gather_atlas_seed", "gather_atlas_tiles", "gather_atlas_stack", "gather_atlas_spread")


def lightning_points(settings):
    import random

    main = random.Random(settings.seed)
    detail = random.Random(settings.detail_seed)
    count = min(settings.main_bends, settings.segments - 1)
    gaps = [main.expovariate(1.0) for _ in range(count + 1)]
    total = sum(gaps)
    minimum_gap = 0.45 / len(gaps)
    free_span = 1.0 - minimum_gap * len(gaps)
    direction = main.choice((-1, 1))
    anchors = [(0.0, 0.0)]
    for index, gap in enumerate(gaps[:-1]):
        position = anchors[-1][0] + minimum_gap + free_span * gap / total
        magnitude = main.uniform(0.55, 1.0)
        anchors.append((position, magnitude * direction))
        direction = -direction
    anchors.append((1.0, 0.0))

    spans = [end[0] - start[0] for start, end in zip(anchors, anchors[1:])]
    divisions = [1] * len(spans)
    for _ in range(settings.segments - len(spans)):
        widest = max(range(len(spans)), key=lambda index: spans[index] / divisions[index])
        divisions[widest] += 1

    points = [anchors[0]]
    for (start, end), span, steps in zip(zip(anchors, anchors[1:]), spans, divisions):
        for step in range(1, steps):
            fraction = (step + detail.uniform(-0.32, 0.32)) / steps
            height = start[1] + (end[1] - start[1]) * fraction
            height += detail.uniform(-0.25, 0.25) * math.sin(math.pi * fraction)
            points.append((start[0] + span * fraction, max(-1.0, min(1.0, height))))
        points.append(end)
    return [((position - 0.5) * settings.length, height * settings.jaggedness)
            for position, height in points]


def slash_values(settings):
    values = {field: getattr(settings, field) for field in _SLASH_FIELDS}
    values["arc_offsets"] = tuple(settings.arc_offsets)
    return values


def arc_radius(settings, progress):
    if not settings.arc_custom:
        return settings.radius
    # Shape-preserving cubic interpolation. Flat sections stay flat.
    values = settings.arc_offsets
    x = progress * 4
    i = min(int(x), 3)
    t = x - i

    def slope(j):
        if j == 0 or j == 4:
            return 0.0
        a = values[j] - values[j - 1]
        b = values[j + 1] - values[j]
        return 2 * a * b / (a + b) if a * b > 0 else 0.0

    offset = values[i] + (values[i + 1] - values[i]) * t * t * (3 - 2 * t)
    offset += t * (1 - t) * ((1 - t) * slope(i) - t * slope(i + 1))
    return settings.radius * (1 + offset / 100)


def arc_knots(settings):
    """Local XYZ coordinates in units of radius, grouped as left, anchor, right."""
    from mathutils import Vector

    if settings.arc_path:
        path = json.loads(settings.arc_path)
        return [[Vector(v).to_3d() for v in knot] for knot in (path["knots"] if isinstance(path, dict) else path)]
    knots = []
    for i in range(5):
        angle = settings.arc * (i / 4 - 0.5)
        center = Vector((math.cos(angle), math.sin(angle))) * (1 + settings.arc_offsets[i] / 100)
        handle = Vector((-center.y, center.x)) * (4 / 3 * math.tan(settings.arc / 16))
        knots.append([v.to_3d() for v in (center - handle, center, center + handle)])
    return knots


def arc_samples(knots, steps):
    from mathutils.geometry import interpolate_bezier

    points = [knots[0][1]]
    for (_, a, b), (c, d, _) in zip(knots, knots[1:]):
        points.extend(interpolate_bezier(a, b, c, d, steps + 1)[1:])
    return points


def spline_stations(settings):
    from mathutils import Vector

    # Equal distances keep the texture and width profile independent of knot spacing.
    knots = arc_knots(settings)
    points = arc_samples(knots, max(32, 4 * settings.segments // (len(knots) - 1)))
    lengths = [0.0]
    for a, b in zip(points, points[1:]):
        lengths.append(lengths[-1] + (b - a).length)
    j = 1
    centers = []
    for i in range(settings.segments + 1):
        distance = lengths[-1] * i / settings.segments
        while j < len(points) - 1 and distance > lengths[j]:
            j += 1
        t = (distance - lengths[j - 1]) / max(lengths[j] - lengths[j - 1], 1e-12)
        centers.append(points[j - 1].lerp(points[j], t) * settings.radius)
    previous_tangent = None
    side = None
    for i, center in enumerate(centers):
        if i == 0:
            tangent = knots[0][2] - knots[0][1]
        elif i == settings.segments:
            tangent = knots[-1][1] - knots[-1][0]
        else:
            tangent = centers[i + 1] - centers[i - 1]
        if tangent.length < 1e-8:
            tangent = centers[min(i + 1, settings.segments)] - centers[max(0, i - 1)]
        tangent.normalize()
        if not tangent.length_squared:
            yield center, Vector((0, 0, 0)), i / settings.segments
            continue
        # Parallel transport avoids a flip when the tangent passes through vertical.
        if previous_tangent is None:
            side = Vector((-tangent.y, tangent.x, 0))
            if side.length < 1e-5:
                side = Vector((0, 1, 0))
        elif previous_tangent.dot(tangent) > -0.999999:
            side = previous_tangent.rotation_difference(tangent) @ side
        side = (side - tangent * tangent.dot(side)).normalized()
        previous_tangent = tangent
        yield center, side, i / settings.segments


_WIDTH_MODES = (("LINEAR", "线性", "分段直线"), ("SMOOTH", "平滑", "中点平滑过渡"),
                ("CUSTOM", "自定义", "横轴从头到尾，纵轴为最大宽度的比例"))


def width_editor():
    try:
        return _slash_session["width_tree"].nodes[0]
    except (KeyError, ReferenceError, IndexError):
        return None


def sync_width_editor(s):
    if s.width_mode != "CUSTOM" or s.style in _TORNADO_STYLES or s.style == "GATHER":
        return
    node = width_editor()
    if node is None:
        tree = bpy.data.node_groups.new(".UVFX Width Preview", "ShaderNodeTree")
        _slash_session["width_tree"] = tree
        node = tree.nodes.new("ShaderNodeFloatCurve")
        node.mapping.initialize()
        points = node.mapping.curves[0].points
        if s.width_data:
            saved = json.loads(s.width_data)["points"]
        else:
            widths = (s.head_width, s.middle_width, s.tail_width)
            s.width_scale = max(widths)
            saved = [(i / 2, w / s.width_scale, "AUTO") for i, w in enumerate(widths)]
        for point, (x, y, kind) in zip((points[0], points[-1]), (saved[0], saved[-1])):
            point.location = (x, y)
            point.handle_type = kind
        for x, y, kind in saved[1:-1]:
            points.new(x, y).handle_type = kind
        _slash_session.pop("width_state", None)
    mapping = node.mapping
    curve = mapping.curves[0]
    state = [(p.location.x, p.location.y, p.handle_type) for p in curve.points]
    if state != _slash_session.get("width_state"):
        mapping.update()
        samples = [round(min(1, max(0, mapping.evaluate(curve, i / 256))), 6) for i in range(257)]
        _slash_session["width_state"] = state
        s.width_data = json.dumps(dict(points=state, samples=samples))


@lru_cache(maxsize=8)
def width_samples(data):
    return json.loads(data)["samples"]


def slash_width(settings, progress):
    if settings.width_mode == "CUSTOM" and settings.width_data:
        samples = width_samples(settings.width_data)
        x = min(1, max(0, progress)) * 256
        i = min(int(x), 255)
        value = samples[i] + (samples[i + 1] - samples[i]) * (x - i)
        return max(0.001, settings.width_scale * value)
    end = settings.head_width if progress < 0.5 else settings.tail_width
    distance = abs(2 * progress - 1)
    if settings.width_mode != "LINEAR":
        distance *= distance
    return settings.middle_width + (end - settings.middle_width) * distance


def slash_stations(settings):
    from mathutils import Vector

    if settings.style == "LIGHTNING":
        points = [Vector(point) for point in lightning_points(settings)]
        distances = [0.0]
        for start, end in zip(points, points[1:]):
            distances.append(distances[-1] + (end - start).length)
        for point, distance in zip(points, distances):
            yield point, Vector((0, 1)), distance / distances[-1]
        return

    if settings.style == "ARC":
        if settings.arc_custom and settings.arc_path:
            yield from spline_stations(settings)
            return
        for index in range(settings.segments + 1):
            progress = index / settings.segments
            angle = settings.arc * (progress - 0.5)
            radial = Vector((math.cos(angle), math.sin(angle)))
            yield radial * arc_radius(settings, progress), -radial, progress
        return

    half_length = settings.length / 2
    half_rise = settings.rise / 2
    if settings.style == "ELBOW":
        points = [(-half_length, -half_rise), (half_length, -half_rise), (half_length, half_rise)]
    else:
        points = [(-half_length, -half_rise), (0, -half_rise), (0, half_rise), (half_length, half_rise)]
    points = [Vector(point) for point in points]
    directions = [end - start for start, end in zip(points, points[1:])]
    lengths = [direction.length for direction in directions]
    normals = [Vector((-direction.y, direction.x)).normalized() for direction in directions]
    total = sum(lengths)
    divisions = [1] * len(lengths)
    for _ in range(settings.segments - len(lengths)):
        longest = max(range(len(lengths)), key=lambda index: lengths[index] / divisions[index])
        divisions[longest] += 1
    corners = [normals[0]]
    for first, second in zip(normals, normals[1:]):
        corners.append((first + second) / (1 + first.dot(second)))
    corners.append(normals[-1])
    distance = 0.0
    for index, count in enumerate(divisions):
        for step in range(count):
            fraction = step / count
            side = corners[index] if not step else normals[index]
            yield points[index] + directions[index] * fraction, side, (distance + lengths[index] * fraction) / total
        distance += lengths[index]
    yield points[-1], corners[-1], 1.0


_TORNADO_STYLES = {"FUNNEL", "HELIX"}
_GRID_STYLE_LABELS = {"LIGHTNING": "闪电", "FUNNEL": "龙卷", "HELIX": "龙卷", "GATHER": "聚气"}
_GRID_STYLE_NAMES = {"LIGHTNING": "UVFX Lightning", "FUNNEL": "UVFX Funnel",
                     "HELIX": "UVFX Helix", "GATHER": "UVFX Gather"}


def tornado_geometry(settings):
    funnel = settings.style == "FUNNEL"
    along_count = settings.rows if funnel else max(settings.segments, math.ceil(settings.turns * 4))
    across_count = settings.segments if funnel else settings.rows
    stride = across_count if funnel else across_count + 1
    tilts = (0.0,) if funnel else (settings.ribbon_tilt,)
    if not funnel and settings.ribbon_cross:
        tilts += (settings.ribbon_tilt + math.pi / 2,)
    vertices, faces, coords = [], [], []
    for tilt in tilts:
        vertex_start = len(vertices)
        for along in range(along_count + 1):
            progress = along / along_count
            if progress <= 0.5:
                radius = settings.base_radius + (settings.waist_radius - settings.base_radius) * (progress * 2)
            else:
                radius = settings.waist_radius + (settings.top_radius - settings.waist_radius) * (progress * 2 - 1)
            for across in range(stride):
                fraction = across / across_count
                angle = math.tau * (fraction + settings.funnel_twist * progress) if funnel else math.tau * settings.turns * progress
                height = progress * settings.height
                radial = radius
                if not funnel:
                    offset = (fraction - 0.5) * settings.ribbon_width
                    radial += offset * math.sin(tilt)
                    height += offset * math.cos(tilt)
                vertices.append((radial * math.cos(angle), radial * math.sin(angle), height))
        for along in range(along_count):
            for across in range(across_count):
                following = (across + 1) % stride if funnel else across + 1
                first = vertex_start + along * stride
                second = first + stride
                faces.append((first + across, first + following, second + following, second + across) if funnel
                             else (first + across, second + across, second + following, first + following))
                progress_start, progress_end = along / along_count, (along + 1) / along_count
                across_start, across_end = across / across_count, (across + 1) / across_count
                if funnel:
                    coords.extend(((across_start, progress_start), (across_end, progress_start),
                                   (across_end, progress_end), (across_start, progress_end)))
                else:
                    coords.extend(((progress_start, across_start), (progress_end, across_start),
                                   (progress_end, across_end), (progress_start, across_end)))
    if funnel and settings.ribbon_cross:
        # Horizontal band centered on the waist, with the shell's UV seam.
        start = len(vertices)
        waist = settings.waist_radius
        if along_count % 2:
            waist += ((settings.base_radius + settings.top_radius) / 2 - waist) / along_count
        width = min(settings.ribbon_width, waist * 1.998)
        for along in range(along_count + 1):
            radius = waist + width * (along / along_count - 0.5)
            for across in range(stride):
                angle = math.tau * (across / stride + settings.funnel_twist / 2)
                vertices.append((radius * math.cos(angle), radius * math.sin(angle), settings.height / 2))
        faces.extend([tuple(start + i for i in reversed(face)) for face in faces])
        coords.extend([coords[i + j] for i in range(0, len(coords), 4) for j in (3, 2, 1, 0)])
    return vertices, faces, coords


_GATHER_DIRECTIONS = (
    ("MIXED", "混合", "混合顺弯、反弯、S 形与反 S 形"),
    ("FORWARD", "顺弯", "从外向内逆时针弯曲"),
    ("REVERSE", "反弯", "从外向内顺时针弯曲"),
    ("SERPENTINE", "S 形与反 S 形", "交替向两侧弯曲，混合两种镜像形状"),
)


def gather_geometry(settings):
    import random
    from mathutils import Vector

    vertices, faces, coords = [], [], []
    group_total = settings.gather_count
    segments, rows = settings.segments, settings.rows
    stride = rows + 1
    variation = settings.gather_variation
    width_variation = settings.gather_width_variation
    profiles = {
        "MIXED": [(1, False), (-1, False), (1, True), (-1, True)],
        "FORWARD": [(1, False)],
        "REVERSE": [(-1, False)],
        "SERPENTINE": [(1, True), (-1, True)],
    }[settings.gather_direction]
    random.Random(settings.seed ^ 0x5A17).shuffle(profiles)
    for group in range(group_total):
        rng = random.Random((settings.seed << 32) ^ group)
        angle = math.tau * (group + rng.uniform(-0.9, 0.9) * variation) / group_total
        radius = settings.radius * (1 + rng.uniform(-0.55, 0.55) * variation)
        swing = settings.arc * (1 + rng.uniform(-0.98, 1.25) * variation)
        elevation = settings.height * rng.uniform(-1, 1) * variation
        width = settings.ribbon_width * (1 + rng.uniform(-0.65, 0.65) * variation)
        # Monotonic Bézier progress lets each strip turn early, late, or gradually.
        early, late = sorted((rng.random(), rng.random()))
        early = (1 - variation) / 3 + variation * early
        late = (1 - variation) * 2 / 3 + variation * late
        radius_power = 2 ** (rng.uniform(-1, 1) * variation)
        direction, serpentine = profiles[group % len(profiles)]
        wave_strength = 0.33 + rng.uniform(-0.08, 0.12) * variation
        width *= 2 ** (rng.uniform(-1.4, 1.0) * width_variation)
        width_peak = 0.5 + rng.uniform(-0.35, 0.35) * width_variation
        centers, widths = [], []
        for index in range(segments + 1):
            progress = index / segments
            remaining = 1 - progress
            if progress <= width_peak:
                width_progress = 0.5 * progress / width_peak
            else:
                width_progress = 1 - 0.5 * remaining / (1 - width_peak)
            widths.append(width * (0.12 + 0.88 * math.sin(math.pi * width_progress)))
            turn_progress = (3 * early * remaining ** 2 * progress
                             + 3 * late * remaining * progress ** 2 + progress ** 3)
            if serpentine:
                turn_progress = 0.35 * turn_progress + wave_strength * math.sin(math.tau * turn_progress)
            heading = angle + direction * swing * turn_progress
            distance = radius * (0.025 + 0.975 * remaining ** radius_power)
            centers.append(Vector((distance * math.cos(heading), distance * math.sin(heading),
                                   elevation * remaining * remaining)))
        for cross_index in range(2 if settings.ribbon_cross else 1):
            start = len(vertices)
            for index, center in enumerate(centers):
                tangent = centers[min(index + 1, segments)] - centers[max(index - 1, 0)]
                side = tangent.cross(Vector((0, 0, 1))).normalized()
                if cross_index:
                    side = tangent.normalized().cross(side)
                for row in range(stride):
                    vertices.append(tuple(center + side * (widths[index] * (row / rows - 0.5))))
            for index in range(segments):
                for row in range(rows):
                    first = start + index * stride + row
                    faces.append((first, first + stride, first + stride + 1, first + 1))
                    u_min, u_max = index / segments, (index + 1) / segments
                    v_min, v_max = row / rows, (row + 1) / rows
                    coords.extend(((u_min, v_min), (u_max, v_min), (u_max, v_max), (u_min, v_max)))
    return vertices, faces, coords


_GATHER_BAKED_UV = "uvfx_gather_baked_uv"
_GATHER_ATLAS_UV = "uvfx_gather_atlas_uv"
_GATHER_ATLAS_AXIS = "uvfx_gather_atlas_axis"
_GATHER_ATLAS_SEED = "uvfx_gather_atlas_seed"
_GATHER_ATLAS_TILES = "uvfx_gather_atlas_tiles"
_GATHER_ATLAS_STACK = "uvfx_gather_atlas_stack"
_GATHER_ATLAS_SPREAD = "uvfx_gather_atlas_spread"
_GATHER_ATLAS_LANES = "uvfx_gather_atlas_lanes"
_GATHER_ATLAS_AXES = (("U", "横条", "沿 U 从外端到中心"), ("V", "竖条", "沿 V 从外端到中心"))
_GATHER_ATLAS_ORIGIN = "UVFX Atlas Origin"
_GATHER_ATLAS_SIZE = "UVFX Atlas Size"


def gather_atlas_rectangles(settings):
    import random

    rng = random.Random(settings.gather_atlas_seed ^ 0x739C)
    width = 1 / settings.gather_atlas_tiles
    spread = settings.gather_atlas_spread
    margin = 0.008
    rectangles = []
    for lane in range(settings.gather_count):
        height = min(0.98, max(0.10, 0.62 + rng.uniform(-0.26, 0.26) * spread))
        position = min(1, max(0, 0.5 + rng.uniform(-0.5, 0.5) * spread))
        bottom = margin + (1 - height - 2 * margin) * position
        rectangles.append((lane * width, bottom, width, height))
    rng.shuffle(rectangles)
    return rectangles


def transform_gather_atlas(mesh, layer, rectangles, axis, unpack=False):
    from array import array

    coords = array("f", [0.0]) * (2 * len(mesh.loops))
    layer.uv.foreach_get("vector", coords)
    for face, (left, bottom, width, height) in zip(mesh.polygons, rectangles):
        for loop in face.loop_indices:
            index = 2 * loop
            u, v = coords[index], coords[index + 1]
            if unpack:
                u, v = (u - left) / width, (v - bottom) / height
                if axis == "V":
                    u, v = v, u
            else:
                if axis == "V":
                    u, v = v, u
                u, v = left + u * width, bottom + v * height
            coords[index], coords[index + 1] = u, v
    layer.uv.foreach_set("vector", coords)


def update_gather_atlas(mesh, uv_name, settings, groups):
    old_name = mesh.get(_GATHER_ATLAS_UV)
    axis = settings.gather_atlas_axis
    old_axis = mesh.get(_GATHER_ATLAS_AXIS, "V")
    tiles = settings.gather_atlas_tiles
    stacked = settings.gather_atlas_stack
    same_seed = mesh.get(_GATHER_ATLAS_SEED) == settings.gather_atlas_seed
    same_spread = mesh.get(_GATHER_ATLAS_SPREAD, 1.0) == settings.gather_atlas_spread
    group_ids = mesh.attributes.get("UVFX Group ID")
    same_groups = old_name and group_ids.data[-1].value == settings.gather_count - 1
    if (old_name == uv_name and settings.gather_atlas and same_seed and same_spread and same_groups
            and old_axis == axis and mesh.get(_GATHER_ATLAS_TILES) == tiles
            and bool(mesh.get(_GATHER_ATLAS_STACK)) == stacked):
        return
    origin = mesh.attributes.get(_GATHER_ATLAS_ORIGIN)
    size = mesh.attributes.get(_GATHER_ATLAS_SIZE)
    old_layer = mesh.uv_layers.get(old_name) if old_name else None
    old_rectangles = None
    if old_layer is not None and origin is not None and size is not None:
        old_rectangles = [(o.vector.x, o.vector.y, s.vector.x, s.vector.y) for o, s in zip(origin.data, size.data)]
        transform_gather_atlas(mesh, old_layer, old_rectangles, old_axis, unpack=True)
    if not settings.gather_atlas:
        for attr_name in (_GATHER_ATLAS_ORIGIN, _GATHER_ATLAS_SIZE):
            attr = mesh.attributes.get(attr_name)
            if attr is not None:
                mesh.attributes.remove(attr)
        if old_name:
            del mesh[_GATHER_ATLAS_UV]
            del mesh[_GATHER_ATLAS_SEED]
            for name in (_GATHER_ATLAS_AXIS, _GATHER_ATLAS_TILES, _GATHER_ATLAS_STACK,
                         _GATHER_ATLAS_LANES, _GATHER_ATLAS_SPREAD):
                if name in mesh:
                    del mesh[name]
        return
    if origin is None:
        mesh.attributes.new(_GATHER_ATLAS_ORIGIN, "FLOAT_VECTOR", "FACE")
    if size is None:
        mesh.attributes.new(_GATHER_ATLAS_SIZE, "FLOAT_VECTOR", "FACE")
    if old_name == uv_name and same_seed and same_spread and same_groups and old_rectangles is not None:
        faces_per_group = len(groups) // settings.gather_count
        layout = old_rectangles[::faces_per_group]
        if old_axis == "U":
            layout = [(y, x, h, w) for x, y, w, h in layout]
        lanes = mesh.get(_GATHER_ATLAS_LANES)
        if lanes is None:
            by_start = {left: lane for lane, left in enumerate(sorted({rect[0] for rect in layout}))}
            lanes = [by_start[left] for left, _, _, _ in layout]
    else:
        layout = gather_atlas_rectangles(settings)
        lanes = [round(left * tiles) for left, _, _, _ in layout]
    width = 1 if stacked else 1 / tiles
    layout = [(0 if stacked else lane * width, bottom, width, height)
              for lane, (_, bottom, _, height) in zip(lanes, layout)]
    if axis == "U":
        layout = [(y, x, h, w) for x, y, w, h in layout]
    rectangles = [layout[group] for group in groups]
    transform_gather_atlas(mesh, mesh.uv_layers[uv_name], rectangles, axis)
    # Adding attributes can invalidate previously fetched attribute pointers in Blender 4.5.
    origin = mesh.attributes.get(_GATHER_ATLAS_ORIGIN)
    size = mesh.attributes.get(_GATHER_ATLAS_SIZE)
    origin.data.foreach_set("vector", [value for x, y, _, _ in rectangles for value in (x, y, 0)])
    axis_value = 2 if axis == "U" else 1
    size.data.foreach_set("vector", [value for _, _, w, h in rectangles for value in (w, h, axis_value)])
    mesh[_GATHER_ATLAS_UV] = uv_name
    mesh[_GATHER_ATLAS_AXIS] = axis
    mesh[_GATHER_ATLAS_SEED] = settings.gather_atlas_seed
    mesh[_GATHER_ATLAS_TILES] = tiles
    mesh[_GATHER_ATLAS_STACK] = stacked
    mesh[_GATHER_ATLAS_SPREAD] = settings.gather_atlas_spread
    mesh[_GATHER_ATLAS_LANES] = list(lanes)


def swap_gather_uv_axes(tree, vector_socket):
    separate = tree.nodes.new("ShaderNodeSeparateXYZ")
    combine = tree.nodes.new("ShaderNodeCombineXYZ")
    tree.links.new(vector_socket, separate.inputs[0])
    for output_axis, input_axis in enumerate((1, 0, 2)):
        tree.links.new(separate.outputs[input_axis], combine.inputs[output_axis])
    return combine.outputs[0]


def configure_gather_atlas_axis(tree, split, value, size):
    nodes, link = tree.nodes, tree.links.new
    if nodes.get("UVFX Atlas Horizontal"):
        return
    axes = nodes.new("ShaderNodeSeparateXYZ")
    link(size, axes.inputs[0])
    horizontal = nodes.new("ShaderNodeMath")
    horizontal.name = "UVFX Atlas Horizontal"
    horizontal.operation = "GREATER_THAN"
    link(axes.outputs["Z"], horizontal.inputs[0])
    horizontal.inputs[1].default_value = 1.5
    # The original curve wiring expects a vertical atlas. Swap its input and output for horizontal strips.
    normalized = split.inputs[0].links[0].from_node.inputs["True"]
    repacked = value.links[0].from_node.inputs["True"].links[0].from_node
    scaled = repacked.inputs[0].links[0].from_node.inputs[0]
    for socket in (normalized, scaled):
        source = socket.links[0].from_socket
        switch = nodes.new("GeometryNodeSwitch")
        switch.input_type = "VECTOR"
        link(horizontal.outputs[0], switch.inputs["Switch"])
        link(source, switch.inputs["False"])
        link(swap_gather_uv_axes(tree, source), switch.inputs["True"])
        link(switch.outputs[0], socket)


def configure_gather_atlas_curve(modifier, uv_name):
    tree = modifier.node_group
    match = tree.nodes.get("UVFX Atlas Source")
    if match and match.inputs[1].default_value == uv_name and tree.nodes.get("UVFX Atlas Horizontal"):
        return
    if tree.users > 1:
        tree = tree.copy()
        modifier.node_group = tree
    nodes, link = tree.nodes, tree.links.new
    match = nodes.get("UVFX Atlas Source")
    remap = next(node for node in nodes if node.label == "Stretch / Squeeze")
    coordinate = remap.inputs[1].links[0].from_socket
    split = coordinate.node
    store = next(node for node in nodes if node.bl_idname == "GeometryNodeStoreNamedAttribute"
                 and node.inputs["Name"].links)
    value = next(socket for socket in store.inputs if socket.name == "Value" and socket.enabled)
    if match:
        match.inputs[1].default_value = uv_name
        size = next(node for node in nodes if node.bl_idname == "GeometryNodeInputNamedAttribute"
                    and node.inputs["Name"].default_value == _GATHER_ATLAS_SIZE)
        configure_gather_atlas_axis(tree, split, value, size.outputs["Attribute"])
        return
    packed = split.inputs[0].links[0].from_socket
    remapped = value.links[0].from_socket

    def vector(operation, first, second):
        node = nodes.new("ShaderNodeVectorMath")
        node.operation = operation
        link(first, node.inputs[0])
        link(second, node.inputs[1])
        return node.outputs[0]

    def atlas_switch(ordinary, atlas):
        node = nodes.new("GeometryNodeSwitch")
        node.input_type = "VECTOR"
        link(enabled.outputs[0], node.inputs["Switch"])
        link(ordinary, node.inputs["False"])
        link(atlas, node.inputs["True"])
        return node.outputs[0]

    origin, size = (nodes.new("GeometryNodeInputNamedAttribute") for _ in range(2))
    for node, name in ((origin, _GATHER_ATLAS_ORIGIN), (size, _GATHER_ATLAS_SIZE)):
        node.data_type = "FLOAT_VECTOR"
        node.inputs["Name"].default_value = name
    match = nodes.new("FunctionNodeCompare")
    match.name = "UVFX Atlas Source"
    match.data_type = "STRING"
    match.operation = "EQUAL"
    link(packed.node.inputs["Name"].links[0].from_socket, match.inputs[0])
    match.inputs[1].default_value = uv_name
    enabled = nodes.new("FunctionNodeBooleanMath")
    enabled.operation = "AND"
    link(match.outputs[0], enabled.inputs[0])
    link(size.outputs["Exists"], enabled.inputs[1])
    origin_value, size_value = origin.outputs["Attribute"], size.outputs["Attribute"]
    normalized = vector("DIVIDE", vector("SUBTRACT", packed, origin_value), size_value)
    if coordinate.name == "X":
        normalized = swap_gather_uv_axes(tree, normalized)
        remapped_atlas = swap_gather_uv_axes(tree, remapped)
    else:
        remapped_atlas = remapped
    repacked = vector("ADD", vector("MULTIPLY", remapped_atlas, size_value), origin_value)
    link(atlas_switch(packed, normalized), split.inputs[0])
    link(atlas_switch(remapped, repacked), value)
    configure_gather_atlas_axis(tree, split, value, size_value)


def offset_gather_uv(mesh, layer, offsets):
    from array import array

    if not any(offsets):
        return
    coords = array("f", [0.0]) * (2 * len(mesh.loops))
    layer.uv.foreach_get("vector", coords)
    for face, offset in zip(mesh.polygons, offsets):
        if offset:
            for loop in face.loop_indices:
                coords[2 * loop] += offset
    layer.uv.foreach_set("vector", coords)


def write_gather_groups(mesh, settings, uv_name):
    import random

    per_group = settings.segments * settings.rows * (2 if settings.ribbon_cross else 1)
    ids = mesh.attributes.get("UVFX Group ID") or mesh.attributes.new("UVFX Group ID", "INT", "FACE")
    phase = mesh.attributes.get("UVFX Flow Phase") or mesh.attributes.new("UVFX Flow Phase", "FLOAT", "FACE")
    rng = random.Random(settings.seed ^ 0x47AF)
    phases = [rng.random() for _ in range(settings.gather_count)]
    groups = [index // per_group for index in range(len(mesh.polygons))]
    face_phases = [phases[group] for group in groups]
    baked_name = mesh.get(_GATHER_BAKED_UV, "")
    old_uv = mesh.uv_layers.get(baked_name) if baked_name else None
    new_uv = mesh.uv_layers.get(uv_name) if settings.gather_bake_phase and not settings.gather_atlas else None
    if old_uv is not None:
        phase = mesh.attributes.get("UVFX Flow Phase")
        old_phases = [item.value for item in phase.data]
        if old_uv == new_uv:
            offset_gather_uv(mesh, new_uv, [new - old for new, old in zip(face_phases, old_phases)])
        else:
            offset_gather_uv(mesh, old_uv, [-old for old in old_phases])
    update_gather_atlas(mesh, uv_name, settings, groups)
    if new_uv is not None:
        if old_uv != new_uv:
            offset_gather_uv(mesh, new_uv, face_phases)
        mesh[_GATHER_BAKED_UV] = new_uv.name
    elif baked_name:
        del mesh[_GATHER_BAKED_UV]
    ids = mesh.attributes.get("UVFX Group ID")
    phase = mesh.attributes.get("UVFX Flow Phase")
    ids.data.foreach_set("value", groups)
    phase.data.foreach_set("value", face_phases)


def slash_geometry(settings):
    if settings.style == "GATHER":
        return gather_geometry(settings)
    if settings.style in _TORNADO_STYLES:
        return tornado_geometry(settings)
    stations = list(slash_stations(settings))
    vertices, faces, coords = slash_sheet(settings, stations)
    if settings.ribbon_cross:
        extra, polygons, uv = slash_sheet(settings, stations, cross=True)
        start = len(vertices)
        vertices.extend(extra)
        faces.extend(tuple(start + i for i in face) for face in polygons)
        coords.extend(uv)
    return vertices, faces, coords


def slash_sheet(settings, stations, cross=False):
    vertices, faces, coords = [], [], []
    stride = settings.rows + 1
    back = []
    for index, (center, side, progress) in enumerate(stations):
        width = slash_width(settings, progress)
        if cross:
            tangent = stations[min(index + 1, settings.segments)][0] - stations[max(index - 1, 0)][0]
            center = center.to_3d()
            side = tangent.to_3d().cross(side.to_3d()).normalized()
        if len(center) == 3 and settings.thickness > 0:
            tangent = stations[min(index + 1, settings.segments)][0] - stations[max(index - 1, 0)][0]
            offset = tangent.to_3d().cross(side).normalized() * (settings.thickness / 2)
        for row in range(stride):
            point = center + side * (width * (row / settings.rows - 0.5))
            if len(point) == 2:
                vertices.append((point.x, point.y, settings.thickness / 2))
            elif settings.thickness > 0:
                vertices.append(tuple(point + offset))
                back.append(tuple(point - offset))
            else:
                vertices.append(tuple(point))

    for column in range(settings.segments):
        for row in range(settings.rows):
            corner = column * stride + row
            faces.append((corner, corner + stride, corner + stride + 1, corner + 1))
            first, second = stations[column][2], stations[column + 1][2]
            lower, upper = row / settings.rows, (row + 1) / settings.rows
            coords.extend(((first, lower), (second, lower), (second, upper), (first, upper)))

    if settings.thickness > 0:
        count = len(vertices)
        vertices.extend(back or [(x, y, -z) for x, y, z in vertices])
        front_faces = faces.copy()
        front_uvs = coords.copy()
        for index, face in enumerate(front_faces):
            faces.append(tuple(vertex + count for vertex in reversed(face)))
            coords.extend(reversed(front_uvs[index * 4:index * 4 + 4]))

        rim = [column * stride for column in range(settings.segments + 1)]
        rim.extend(settings.segments * stride + row for row in range(1, stride))
        rim.extend(column * stride + settings.rows for column in reversed(range(settings.segments)))
        rim.extend(range(settings.rows - 1, 0, -1))
        edges = list(zip(rim, rim[1:] + rim[:1]))
        lengths = [math.dist(vertices[start], vertices[end]) for start, end in edges]
        perimeter = sum(lengths)
        distance = 0.0
        for (start, end), length in zip(edges, lengths):
            first, second = distance / perimeter, (distance + length) / perimeter
            faces.append((end, start, start + count, end + count))
            coords.extend(((second, 1.02), (first, 1.02), (first, 1.12), (second, 1.12)))
            distance += length
    return vertices, faces, coords


def slash_mesh(settings, original=None, source="UVMap"):
    vertices, faces, coords = slash_geometry(settings)
    same_topology = original is not None and len(vertices) == len(original.vertices) and (
        len(faces) == len(original.polygons) and
        all(tuple(face.vertices) == expected for face, expected in zip(original.polygons, faces))
    )
    name = _GRID_STYLE_NAMES.get(settings.style, "UVFX Slash")
    mesh = original.copy() if same_topology else bpy.data.meshes.new(name)
    if same_topology:
        mesh.vertices.foreach_set("co", [coordinate for vertex in vertices for coordinate in vertex])
    else:
        mesh.from_pydata(vertices, [], faces)
        if original is not None:
            for material in original.materials:
                mesh.materials.append(material)
    if not mesh.uv_layers.get(source):
        uv = mesh.uv_layers.new(name=source)
        uv.uv.foreach_set("vector", [coordinate for pair in coords for coordinate in pair])
        source = uv.name
    if settings.style == "GATHER":
        write_gather_groups(mesh, settings, source)
    mesh.update()
    return mesh, same_topology


_slash_session = {}


def gather_preview_material(settings, atlas_axis):
    material = bpy.data.materials.new("UVFX Gather · Temporary Preview")
    if not material.node_tree:
        material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    nodes, link = tree.nodes, tree.links.new

    def scalar(operation, first, second=None):
        node = nodes.new("ShaderNodeMath")
        node.operation = operation
        for index, operand in enumerate((first, second)):
            if isinstance(operand, (int, float)):
                node.inputs[index].default_value = operand
            elif operand is not None:
                link(operand, node.inputs[index])
        return node.outputs[0]

    uv = nodes.new("ShaderNodeUVMap")
    uv.name = "UVFX Gather UV"
    separate = nodes.new("ShaderNodeSeparateXYZ")
    link(uv.outputs[0], separate.inputs[0])
    if atlas_axis:
        atlas_vectors = []
        for name in (_GATHER_ATLAS_ORIGIN, _GATHER_ATLAS_SIZE):
            attribute = nodes.new("ShaderNodeAttribute")
            attribute.attribute_name = name
            axes = nodes.new("ShaderNodeSeparateXYZ")
            link(attribute.outputs["Vector"], axes.inputs[0])
            atlas_vectors.append(axes.outputs)
        origin, size = atlas_vectors
        length_axis, width_axis = ("X", "Y") if atlas_axis == "U" else ("Y", "X")
        along = scalar("DIVIDE", scalar("SUBTRACT", separate.outputs[length_axis], origin[length_axis]), size[length_axis])
        across = scalar("DIVIDE", scalar("SUBTRACT", separate.outputs[width_axis], origin[width_axis]), size[width_axis])
    else:
        along, across = separate.outputs["X"], separate.outputs["Y"]
    phase = nodes.new("ShaderNodeAttribute")
    phase.attribute_name = "UVFX Flow Phase"
    clock = nodes.new("ShaderNodeValue")
    clock.name = "UVFX Gather Time"
    baked = nodes.new("ShaderNodeValue")
    baked.name = "UVFX Gather Phase Baked"
    along = scalar("SUBTRACT", along, scalar("MULTIPLY", phase.outputs["Fac"], baked.outputs[0]))
    sample = scalar("SUBTRACT", scalar("ADD", along, phase.outputs["Fac"]), clock.outputs[0])
    image = nodes.new("ShaderNodeTexImage")
    image.name = "UVFX Gather Image"
    image.extension = "REPEAT"
    image.image = settings.gather_image
    combine = nodes.new("ShaderNodeCombineXYZ")
    if atlas_axis:
        tiled = scalar("ADD", origin[length_axis], scalar("MULTIPLY", size[length_axis], scalar("FRACT", sample)))
        link(separate.outputs[width_axis], combine.inputs[width_axis])
        link(tiled, combine.inputs[length_axis])
    else:
        link(sample, combine.inputs["X"])
        link(across, combine.inputs["Y"])
    link(combine.outputs[0], image.inputs["Vector"])
    pulse = scalar("POWER", scalar("FRACT", sample), 5.0)
    fade = scalar("SINE", scalar("MULTIPLY", along, math.pi))
    edge = scalar("SINE", scalar("MULTIPLY", across, math.pi))
    mask = nodes.new("ShaderNodeMath")
    mask.name = "UVFX Gather Mask"
    mask.operation = "MULTIPLY"
    link(scalar("MULTIPLY", fade, edge), mask.inputs[0])
    emission = nodes.new("ShaderNodeEmission")
    emission.name = "UVFX Gather Color"
    emission.inputs["Strength"].default_value = 1.4
    mix = nodes.new("ShaderNodeMixShader")
    link(mask.outputs[0], mix.inputs[0])
    link(nodes.new("ShaderNodeBsdfTransparent").outputs[0], mix.inputs[1])
    link(emission.outputs[0], mix.inputs[2])
    link(mix.outputs[0], nodes.new("ShaderNodeOutputMaterial").inputs["Surface"])
    procedural = nodes.new("ShaderNodeMath")
    procedural.name = "UVFX Gather Pulse"
    procedural.operation = "MULTIPLY"
    link(pulse, procedural.inputs[0])
    procedural.inputs[1].default_value = 1.0
    set_gather_image(material, settings.gather_image)
    return material


def set_gather_image(material, image):
    tree = material.node_tree
    texture = tree.nodes["UVFX Gather Image"]
    texture.image = image
    mask = tree.nodes["UVFX Gather Mask"].inputs[1]
    color = tree.nodes["UVFX Gather Color"].inputs["Color"]
    if image:
        tree.links.new(texture.outputs["Color"], mask)
        tree.links.new(texture.outputs["Color"], color)
    else:
        tree.links.new(tree.nodes["UVFX Gather Pulse"].outputs[0], mask)
        for link in list(color.links):
            tree.links.remove(link)
        color.default_value = (0.35, 0.8, 1.0, 1.0)


def attach_gather_preview(mesh, settings, uv_name):
    material = _slash_session.get("gather_material")
    atlas_axis = mesh.get(_GATHER_ATLAS_AXIS, "V") if mesh.get(_GATHER_ATLAS_UV) == uv_name else ""
    if material is None or material.get("uvfx_gather_atlas_axis") != atlas_axis:
        previous = material
        material = gather_preview_material(settings, atlas_axis)
        material["uvfx_gather_atlas_axis"] = atlas_axis
        if previous:
            previous_clock = previous.node_tree.nodes["UVFX Gather Time"].outputs[0]
            material.node_tree.nodes["UVFX Gather Time"].outputs[0].default_value = previous_clock.default_value
        _slash_session["gather_material"] = material
    nodes = material.node_tree.nodes
    nodes["UVFX Gather UV"].uv_map = uv_name
    nodes["UVFX Gather Phase Baked"].outputs[0].default_value = float(mesh.get(_GATHER_BAKED_UV) == uv_name)
    mesh.materials.append(material)
    mesh.polygons.foreach_set("material_index", [len(mesh.materials) - 1] * len(mesh.polygons))


def saved_gather_material(obj):
    return next((material for material in obj.data.materials
                 if material and "uvfx_gather_speed" in material), None) if obj else None


def save_gather_material(context, obj, material, speed, playing):
    material.name = "UVFX Gather · Flow"
    material["uvfx_gather_speed"] = speed
    material["uvfx_gather_playing"] = playing
    if playing:
        scene = context.scene
        clock = material.node_tree.nodes["UVFX Gather Time"].outputs[0]
        driver = clock.driver_add("default_value").driver
        for name, path in (("fps", "render.fps"), ("fps_base", "render.fps_base")):
            variable = driver.variables.new()
            variable.name = name
            variable.type = "SINGLE_PROP"
            variable.targets[0].id_type = "SCENE"
            variable.targets[0].id = scene
            variable.targets[0].data_path = path
        driver.expression = f"{clock.default_value!r} + (frame - ({scene.frame_current_final!r})) * ({speed!r}) * fps_base / fps"
    old = saved_gather_material(obj)
    slots = obj.data.materials
    if old:
        index = next(i for i, item in enumerate(slots) if item == old)
        slots[index] = material
        if not old.users:
            bpy.data.materials.remove(old)
    else:
        index = len(slots)
        slots.append(material)
    obj.data.polygons.foreach_set("material_index", [index] * len(obj.data.polygons))
    bpy.ops.object.uv_effects_texture("EXEC_DEFAULT", mode="OFF")
    modifier = active_effect(context)
    if modifier and material.get("uvfx_gather_atlas_axis"):
        material.node_tree.nodes["UVFX Gather UV"].uv_map = parameter_get(modifier, "Output UV")


def update_gather_image(settings, context):
    material = _slash_session.get("gather_material")
    if material:
        set_gather_image(material, settings.gather_image)


def tick_gather_preview():
    import time

    material = _slash_session.get("gather_material")
    wm = bpy.context.window_manager
    if material is None or wm is None:
        return None
    settings = wm.uvfx_slash_preview
    if not settings.gather_playing:
        return None
    now = time.monotonic()
    elapsed = now - _slash_session.get("gather_clock", now)
    _slash_session["gather_clock"] = now
    clock = material.node_tree.nodes["UVFX Gather Time"].outputs[0]
    clock.default_value = (clock.default_value + elapsed * settings.gather_speed) % 1.0
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return 1 / 30


def update_gather_playback(settings, context):
    _slash_session.pop("gather_clock", None)
    if settings.gather_playing and _slash_session.get("gather_material"):
        if not bpy.app.timers.is_registered(tick_gather_preview):
            bpy.app.timers.register(tick_gather_preview)


class OBJECT_OT_uvfx_gather_reset(bpy.types.Operator):
    bl_idname = "object.uvfx_gather_reset"
    bl_label = "重置流动"

    def execute(self, context):
        material = _slash_session.get("gather_material")
        if not material:
            return {"CANCELLED"}
        material.node_tree.nodes["UVFX Gather Time"].outputs[0].default_value = 0
        _slash_session.pop("gather_clock", None)
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}


def slash_preview_for(obj):
    return _slash_session.get("preview") if _slash_session.get("target") == obj else None


def slash_preview_source(obj, mesh):
    if obj and mesh:
        modifier = next((item for item in obj.modifiers if is_uv_effect(item)), None)
        if modifier:
            name = parameter_get(modifier, "Source UV")
            if mesh.uv_layers.get(name):
                return name
    return OBJECT_OT_uvfx_slash.source_name(mesh)


def update_slash_preview(settings, context):
    if _slash_session and not bpy.app.timers.is_registered(flush_slash_preview):
        bpy.app.timers.register(flush_slash_preview, first_interval=0.05)


def flush_slash_preview():
    context = bpy.context
    if context.window_manager:
        rebuild_slash_preview(context.window_manager.uvfx_slash_preview, context)
    return None


def rebuild_slash_preview(settings, context):
    preview = _slash_session.get("preview")
    if not preview or slash_invalid_width(settings):
        return
    original = _slash_session.get("target")
    source = original.data if original else None
    previous = preview.data
    if "curve" in _slash_session:
        _native_sessions[_slash_session["curve"].session_uid]["values"] = slash_values(settings)
    if settings.style != "GATHER":
        # Blender can restore an older object-mode snapshot when undo crosses Tab.
        # Keep its Mesh ID alive for the entire native edit session, even on resize.
        vertices, faces, coords = slash_geometry(settings)

        def matches(mesh):
            return (len(mesh.vertices) == len(vertices) and len(mesh.polygons) == len(faces)
                    and all(tuple(poly.vertices) == face for poly, face in zip(mesh.polygons, faces)))

        changed = not matches(previous)
        if changed:
            previous.clear_geometry()
            previous.from_pydata(vertices, [], faces)
        else:
            previous.vertices.foreach_set("co", [v for xyz in vertices for v in xyz])
        _slash_session["rebuild"] = source is not None and not matches(source)
        uv_name = slash_preview_source(original, source)
        layer = previous.uv_layers.get(uv_name)
        if not layer:
            layer = previous.uv_layers.new(name=uv_name)
            changed = True
        if source is None or _slash_session["rebuild"] or not source.uv_layers.get(uv_name):
            layer.uv.foreach_set("vector", [v for uv in coords for v in uv])
        elif changed:
            buf = [0.0] * (len(coords) * 2)
            source.uv_layers[uv_name].uv.foreach_get("vector", buf)
            layer.uv.foreach_set("vector", buf)
        previous.update()
        return
    uv_name = slash_preview_source(original, source)
    mesh, same_topology = slash_mesh(settings, source, uv_name)
    old_flow = _slash_session.get("gather_material")
    if settings.style == "GATHER":
        attach_gather_preview(mesh, settings, uv_name)
    preview.data = mesh
    _slash_session["rebuild"] = source is not None and not same_topology
    if not previous.users:
        bpy.data.meshes.remove(previous)
    if old_flow and not old_flow.users and old_flow != _slash_session.get("gather_material"):
        bpy.data.materials.remove(old_flow)
    if context.area:
        context.area.tag_redraw()


def slash_invalid_width(settings):
    if settings.style == "HELIX":
        return settings.ribbon_width >= settings.height / settings.turns
    if settings.style in {"LIGHTNING", "FUNNEL", "GATHER"}:
        return False
    if settings.style == "ARC":
        if settings.arc_custom and settings.arc_path:
            return any(side.length_squared < 1e-10 for _, side, _ in spline_stations(settings))
        if settings.arc_custom:
            return any(slash_width(settings, t) >= 2 * arc_radius(settings, t)
                       for t in (i / settings.segments for i in range(settings.segments + 1)))
        limit = 2 * settings.radius
    else:
        limit = min(settings.length / (2 if settings.style == "STEP" else 1), settings.rise)
    if settings.width_mode == "CUSTOM" and settings.width_data:
        return settings.width_scale * max(width_samples(settings.width_data)) >= limit
    return max(settings.head_width, settings.middle_width, settings.tail_width) >= limit


def clear_slash_session(*args):
    close_native_arc()
    tree = _slash_session.pop("width_tree", None)
    if tree is not None:
        try:
            if not tree.users:
                bpy.data.node_groups.remove(tree)
        except ReferenceError:
            pass
    if bpy.app.timers.is_registered(flush_slash_preview):
        bpy.app.timers.unregister(flush_slash_preview)
    if bpy.app.timers.is_registered(tick_gather_preview):
        bpy.app.timers.unregister(tick_gather_preview)
    material = _slash_session.get("gather_material")
    preview = _slash_session.pop("preview", None)
    target = _slash_session.get("target")
    layer = _slash_session.get("view_layer")
    selected = _slash_session.get("selected")
    _slash_session.clear()
    if target is not None and layer is not None:
        try:
            target.hide_set(False, view_layer=layer)
            target.select_set(selected, view_layer=layer)
        except (ReferenceError, RuntimeError):
            pass
    if preview is not None:
        try:
            mesh = preview.data
            bpy.data.objects.remove(preview, do_unlink=True)
            if not mesh.users:
                bpy.data.meshes.remove(mesh)
        except ReferenceError:
            pass
    if material is not None and not material.users:
        bpy.data.materials.remove(material)


def update_arc_z(settings, context):
    curve = _slash_session.get("curve")
    if curve is not None:
        configure_arc_z(curve, settings)


def configure_arc_z(curve, settings):
    # Blender's 2D mode projects every point onto Z=0. Only use it for flat paths.
    _slash_session.pop("locked_z", None)
    data = curve.data
    if settings.free_arc_z:
        if data.dimensions != "3D":
            data.dimensions = "3D"
        return
    if len(data.splines) != 1:
        return
    points = data.splines[0].bezier_points
    heights = [(p.handle_left.z, p.co.z, p.handle_right.z) for p in points]
    if any(any(triple) for triple in heights):
        _slash_session["locked_z"] = heights
    elif data.dimensions != "2D":
        data.dimensions = "2D"
        data.fill_mode = "NONE"


def constrain_arc_z(curve, settings):
    if settings.free_arc_z:
        if curve.data.dimensions != "3D":
            configure_arc_z(curve, settings)
        return
    if curve.data.dimensions == "2D" or len(curve.data.splines) != 1:
        return
    points = curve.data.splines[0].bezier_points
    heights = _slash_session.get("locked_z")
    if heights is None or len(heights) != len(points):
        # Native subdivision, deletion and extrusion change the point mapping.
        configure_arc_z(curve, settings)
        return
    changed = False
    for p, (left, center, right) in zip(points, heights):
        if p.co.z != center:
            p.co.z = center
            changed = True
        if p.handle_left.z != left:
            p.handle_left.z = left
            changed = True
        if p.handle_right.z != right:
            p.handle_right.z = right
            changed = True
    if changed:
        curve.data.update_tag()


class UVFX_PG_slash_preview(bpy.types.PropertyGroup):
    free_arc_z: bpy.props.BoolProperty(
        name="允许编辑 Z", default=False, update=update_arc_z,
        description="开启后可沿刀光本地 Z 轴移动控制点和手柄，关闭后保持当前高度",
    )
    highlight_arc: bpy.props.BoolProperty(name="高亮样条线", default=True)
    style: bpy.props.EnumProperty(update=update_slash_preview, name="形状", items=(
        ("ARC", "弧形", ""), ("ELBOW", "L 形", ""), ("STEP", "Z 形折线", ""),
        ("LIGHTNING", "闪电", ""),
        ("FUNNEL", "漏斗壳", ""), ("HELIX", "螺旋带", ""), ("GATHER", "聚气", ""),
    ))
    radius: bpy.props.FloatProperty(update=update_slash_preview, name="中心线半径", default=1, min=0.001, step=1)
    arc: bpy.props.FloatProperty(update=update_slash_preview, name="弧度", subtype="ANGLE", default=math.radians(220),
                                 min=0.001, max=math.radians(359))
    arc_custom: bpy.props.BoolProperty(update=update_slash_preview, name="贝塞尔曲线")
    arc_path: bpy.props.StringProperty(update=update_slash_preview, options={"HIDDEN"})
    arc_offsets: bpy.props.FloatVectorProperty(
        update=update_slash_preview, name="半径偏移 (%)", size=5, min=-95, max=300,
        description="相对中心线半径的百分比，负值向内收，正值向外扩", precision=1, step=50,
    )
    length: bpy.props.FloatProperty(update=update_slash_preview, name="横向长度", default=2, min=0.001, step=1)
    rise: bpy.props.FloatProperty(update=update_slash_preview, name="纵向高度", default=1, min=0.001, step=1)
    segments: bpy.props.IntProperty(update=update_slash_preview, name="长度分段", default=40, min=3, max=256)
    rows: bpy.props.IntProperty(update=update_slash_preview, name="宽度分段", default=3, min=1, max=32)
    head_width: bpy.props.FloatProperty(update=update_slash_preview, name="头", default=0.50, min=0.001, step=1)
    width_mode: bpy.props.EnumProperty(name="宽度插值", items=_WIDTH_MODES, default="SMOOTH", update=update_slash_preview)
    width_scale: bpy.props.FloatProperty(name="最大宽度", default=0.5, min=0.001, step=1, update=update_slash_preview)
    width_data: bpy.props.StringProperty(options={"HIDDEN"}, update=update_slash_preview)
    middle_width: bpy.props.FloatProperty(update=update_slash_preview, name="中", default=0.32, min=0.001, step=1)
    tail_width: bpy.props.FloatProperty(update=update_slash_preview, name="尾", default=0.025, min=0.001, step=1)
    thickness: bpy.props.FloatProperty(update=update_slash_preview, name="厚度", default=0, min=0, step=1)
    jaggedness: bpy.props.FloatProperty(update=update_slash_preview, name="折线振幅", default=0.18, min=0, step=1)
    seed: bpy.props.IntProperty(update=update_slash_preview, name="主形种子", default=0, min=0)
    detail_seed: bpy.props.IntProperty(update=update_slash_preview, name="细节种子", default=0, min=0)
    main_bends: bpy.props.IntProperty(
        update=update_slash_preview, name="大折角数", default=2, min=1, max=12,
        description="主轮廓的明显转折；实际数量不超过长度分段减一",
    )
    lock_main: bpy.props.BoolProperty(name="锁主形")
    height: bpy.props.FloatProperty(update=update_slash_preview, name="高度", default=2, min=0.01, step=1)
    base_radius: bpy.props.FloatProperty(update=update_slash_preview, name="底部", default=0.12, min=0.001, step=1)
    waist_radius: bpy.props.FloatProperty(update=update_slash_preview, name="腰部", default=0.30, min=0.001, step=1)
    top_radius: bpy.props.FloatProperty(update=update_slash_preview, name="顶部", default=0.90, min=0.001, step=1)
    turns: bpy.props.FloatProperty(update=update_slash_preview, name="圈数", default=1.5, min=0.125, max=16, step=1)
    funnel_twist: bpy.props.FloatProperty(update=update_slash_preview, name="扭转圈数",
                                         default=0, min=-4, max=4, step=1)
    ribbon_width: bpy.props.FloatProperty(update=update_slash_preview, name="带宽", default=0.24, min=0.001, step=1)
    ribbon_tilt: bpy.props.FloatProperty(update=update_slash_preview, name="面片倾斜", subtype="ANGLE",
                                         min=-math.pi / 2, max=math.pi / 2,
                                         description="0° 竖立，±90° 沿半径横铺")
    gather_count: bpy.props.IntProperty(update=update_slash_preview, name="风带组数", default=12, min=1, max=64)
    gather_variation: bpy.props.FloatProperty(update=update_slash_preview, name="形状随机", default=0.8, min=0, max=1,
                                             subtype="FACTOR", description="随机化每条风带的弯度、拐弯位置和收拢曲线")
    gather_direction: bpy.props.EnumProperty(name="路径走向", items=_GATHER_DIRECTIONS, default="MIXED",
                                             update=update_slash_preview)
    gather_width_variation: bpy.props.FloatProperty(
        name="带宽随机", default=0.45, min=0, max=1, subtype="FACTOR", update=update_slash_preview,
        description="在形状随机的基础上拉开各条带宽的差异，并随机改变最宽的位置",
    )
    gather_bake_phase: bpy.props.BoolProperty(
        name="随机偏移写入 UV", default=True, update=update_slash_preview,
        description="沿 U 平移每组风带的 UV，同组十字面片共用偏移",
    )
    gather_atlas: bpy.props.BoolProperty(
        name="按风带排布", update=update_slash_preview,
        description="每组风带分配一个独立的 UV 条带，同组十字面片重叠",
    )
    gather_atlas_axis: bpy.props.EnumProperty(name="方向", items=_GATHER_ATLAS_AXES, default="V",
                                             update=update_slash_preview)
    gather_atlas_seed: bpy.props.IntProperty(name="UV 种子", min=0, update=update_slash_preview)
    gather_atlas_spread: bpy.props.FloatProperty(
        name="UV 错落", default=1.0, min=0, max=2, precision=2, update=update_slash_preview,
        description="拉大各组沿风带长度方向的起点和长度差；1 保持原有幅度",
    )
    gather_atlas_tiles: bpy.props.IntProperty(
        name="带宽平铺数", default=10, min=1, max=256, update=update_slash_preview,
        description="匹配材质平铺数：横条用 Y，竖条用 X；每条占一个重复周期",
    )
    gather_atlas_stack: bpy.props.BoolProperty(
        name="叠成一行", update=update_slash_preview,
        description="所有风带沿宽度方向共享 0–1，保留长度和起点的错落",
    )
    gather_keep_material: bpy.props.BoolProperty(
        name="保存流动材质", default=True, description="确认后保留贴图、淡出和当前相位，播放中则随时间轴继续滚动",
    )
    gather_image: bpy.props.PointerProperty(name="流动贴图", type=bpy.types.Image, update=update_gather_image)
    gather_speed: bpy.props.FloatProperty(name="流速 U/秒", default=0.8, soft_min=-4, soft_max=4)
    gather_playing: bpy.props.BoolProperty(name="播放流动", options={"SKIP_SAVE"}, update=update_gather_playback)
    ribbon_cross: bpy.props.BoolProperty(update=update_slash_preview, name="十字面片",
                                        description="增加一条沿同一路径、横向与主带垂直的面片")
    allow_rebuild: bpy.props.BoolProperty(name="允许重建并重新铺 UV", options={"SKIP_SAVE"})


def draw_arc_highlight():
    context = bpy.context
    curve = _slash_session.get("curve")
    if curve is None or context.mode != "EDIT_CURVE" or not context.space_data.overlay.show_overlays:
        return
    try:
        if curve != context.edit_object or not context.window_manager.uvfx_slash_preview.highlight_arc:
            return
        splines = curve.data.splines
        if len(splines) != 1 or splines[0].use_cyclic_u:
            return
        knots = [(p.handle_left.copy(), p.co.copy(), p.handle_right.copy()) for p in splines[0].bezier_points]
        world = curve.matrix_world.copy()
    except ReferenceError:
        # An undo across edit mode can invalidate the old curve before the next redraw.
        return
    if len(knots) < 2:
        return

    import gpu
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    from gpu_extras.batch import batch_for_shader

    scale = context.preferences.system.ui_scale
    region, view = context.region, context.region_data
    steps = 32
    points = [location_3d_to_region_2d(region, view, world @ v) for v in arc_samples(knots, steps)]
    lines = []
    # Leave a small screen-space gap for Blender's native selection dots.
    for start in range(0, len(points) - 1, steps):
        first, last = points[start], points[start + steps]
        for i in range(start, start + steps):
            a, b = points[i], points[i + 1]
            if a is None or b is None:
                continue
            direction = (b - a).normalized()
            if first is not None:
                a = a + direction * max(0, 4 * scale - (a - first).length)
            if last is not None:
                b = b - direction * max(0, 4 * scale - (b - last).length)
            if (b - a).dot(direction) > 0:
                lines.extend((a, b))
    if not lines:
        return
    viewport = gpu.state.viewport_get()[2:]
    for width, color in ((4.5, (0.01, 0.06, 0.09, 1)), (2.5, (0.04, 0.92, 1, 1))):
        draw_colored_lines(lines, width * scale, color, viewport)


def read_native_arc(curve, radius):
    splines = curve.data.splines
    if len(splines) != 1:
        return None
    spline = splines[0]
    points = spline.bezier_points
    if spline.use_cyclic_u or len(points) < 2:
        return None
    return json.dumps({
        "knots": [[tuple(v / radius) for v in (p.handle_left, p.co, p.handle_right)] for p in points],
        "types": [(p.handle_left_type, p.handle_right_type) for p in points],
    })


def sync_native_arc():
    curve = _slash_session.get("curve")
    if curve is None:
        return False
    s = bpy.context.window_manager.uvfx_slash_preview
    constrain_arc_z(curve, s)
    path = read_native_arc(curve, s.radius)
    if path and path != _slash_session.get("last_path"):
        _slash_session["last_path"] = path
        s.arc_path = path
    if _slash_session.get("invalid") != (path is None):
        _slash_session["invalid"] = path is None
        for area in bpy.context.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return bool(path)


def tick_native_arc():
    if "curve" not in _slash_session:
        return None
    try:
        if _slash_session.pop("enter_edit", False):
            # Push outside the invoking operator so Blender records a separate edit-mode baseline.
            if bpy.context.object == _slash_session["curve"] and bpy.context.mode == "OBJECT":
                bpy.ops.ed.undo_push(message="刀光中心线")
                bpy.ops.object.mode_set(mode="EDIT")
                bpy.ops.ed.undo_push(message="开始编辑刀光")
        sync_native_arc()
    except ReferenceError:
        clear_slash_session()
        return None
    return 0.033


def close_native_arc():
    if bpy.app.timers.is_registered(tick_native_arc):
        bpy.app.timers.unregister(tick_native_arc)
    curve = _slash_session.pop("curve", None)
    if curve is None:
        return
    try:
        if curve.mode == "EDIT" and bpy.context.object == curve:
            bpy.ops.object.mode_set(mode="OBJECT")
        data = curve.data
        bpy.data.objects.remove(curve, do_unlink=True)
        if not data.users:
            bpy.data.curves.remove(data)
    except ReferenceError:
        pass
    _slash_session.pop("invalid", None)
    _slash_session.pop("last_path", None)
    active = _slash_session.pop("previous_active", None)
    if active and active in bpy.context.view_layer.objects:
        bpy.context.view_layer.objects.active = bpy.context.view_layer.objects[active]
    for obj in _slash_session.pop("previous_selection", []):
        if obj in bpy.context.view_layer.objects:
            bpy.context.view_layer.objects[obj].select_set(True)


class OBJECT_OT_uvfx_arc_edit(bpy.types.Operator):
    bl_idname = "object.uvfx_arc_edit"
    bl_label = "编辑刀光样条线"
    bl_description = "在 Blender 曲线编辑模式中调整刀光中心线"
    bl_options = {"UNDO"}

    def execute(self, context):
        s = context.window_manager.uvfx_slash_preview
        if not _slash_session or s.style != "ARC" or context.mode != "OBJECT":
            return {"CANCELLED"}
        curve = _slash_session.get("curve")
        if curve is None:
            preview = _slash_session["preview"]
            data = bpy.data.curves.new("UVFX Path", "CURVE")
            data.dimensions = "3D"
            data.resolution_u = 24
            spline = data.splines.new("BEZIER")
            s.arc_custom = True
            knots = arc_knots(s)
            saved = json.loads(s.arc_path) if s.arc_path else []
            types = saved.get("types") if isinstance(saved, dict) else None
            spline.bezier_points.add(len(knots) - 1)
            for i, (p, knot) in enumerate(zip(spline.bezier_points, knots)):
                p.handle_left_type = p.handle_right_type = "FREE"
                p.handle_left, p.co, p.handle_right = [(v * s.radius).to_3d() for v in knot]
                p.select_control_point = p.select_left_handle = p.select_right_handle = False
            for i, p in enumerate(spline.bezier_points):
                left, right = types[i] if types else ("ALIGNED", "ALIGNED")
                if not types and (p.handle_left - p.co).cross(p.handle_right - p.co).length > 1e-6:
                    left = right = "FREE"
                p.handle_left_type, p.handle_right_type = left, right
            curve = bpy.data.objects.new("刀光中心线", data)
            context.collection.objects.link(curve)
            configure_arc_z(curve, s)
            curve.matrix_world = preview.matrix_world
            curve.show_in_front = True
            curve.hide_render = True
            preview.show_in_front = False
            _slash_session.update(curve=curve, previous_active=context.object.name if context.object else None,
                                  previous_selection=[o.name for o in context.selected_objects])
        for obj in context.selected_objects:
            obj.select_set(False)
        curve.select_set(True)
        context.view_layer.objects.active = curve
        target = _slash_session.get("target")
        preview = _slash_session["preview"]
        if len(_native_sessions) >= 64:
            _native_sessions.pop(next(iter(_native_sessions)))
        _native_sessions[curve.session_uid] = dict(
            name=curve.name, mesh=preview.name, preview_uid=preview.session_uid,
            target_name=target.name if target else None, values=slash_values(s),
            previous_active=_slash_session["previous_active"],
            previous_selection=_slash_session["previous_selection"],
            selected=_slash_session.get("selected", False),
        )
        _slash_session["enter_edit"] = True
        if not bpy.app.timers.is_registered(tick_native_arc):
            bpy.app.timers.register(tick_native_arc)
        return {"FINISHED"}


# Object-mode undo can replace RNA wrappers. Only reconnect helpers created
# by this editor in this file, never arbitrary objects with a matching name.
_native_sessions = {}


def native_history_changed(*args):
    if not _native_sessions or (_slash_session and "curve" not in _slash_session):
        return
    try:
        if "curve" in _slash_session:
            if _slash_session["curve"].data is None or _slash_session["preview"].data is None:
                return
            _slash_session.pop("last_path", None)
            return
    except ReferenceError:
        _slash_session.clear()
    for uid, session in reversed(_native_sessions.items()):
        curve = bpy.data.objects.get(session["name"])
        if not curve or curve.session_uid != uid:
            continue
        preview = bpy.data.objects.get(session["mesh"])
        target = bpy.data.objects.get(session["target_name"]) if session["target_name"] else None
        if not preview or preview.session_uid != session["preview_uid"]:
            continue
        s = bpy.context.window_manager.uvfx_slash_preview
        for field, value in session["values"].items():
            setattr(s, field, value)
        _slash_session.update(curve=curve, preview=preview, target=target,
                              previous_active=session["previous_active"],
                              previous_selection=session["previous_selection"],
                              view_layer=bpy.context.view_layer, selected=session["selected"])
        if not bpy.app.timers.is_registered(tick_native_arc):
            bpy.app.timers.register(tick_native_arc)
        break


def forget_native_history(*args):
    _native_sessions.clear()


def slash_before_undo(*args):
    if "curve" not in _slash_session:
        clear_slash_session()


class OBJECT_OT_uvfx_slash_finish(bpy.types.Operator):
    bl_idname = "object.uvfx_slash_finish"
    bl_label = "结束刀光预览"
    bl_options = {"UNDO"}

    apply: bpy.props.BoolProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        if not _slash_session:
            return {"CANCELLED"}
        if "curve" in _slash_session:
            if self.apply and not sync_native_arc():
                self.report({"WARNING"}, "请保留一条开放贝塞尔曲线，至少两个点")
                return {"CANCELLED"}
            if context.mode == "EDIT_CURVE" and context.object == _slash_session["curve"]:
                bpy.ops.object.mode_set(mode="OBJECT")
        if not self.apply:
            clear_slash_session()
            return {"FINISHED"}
        if context.mode != "OBJECT":
            self.report({"WARNING"}, "请切回物体模式后确认")
            return {"CANCELLED"}
        settings = context.window_manager.uvfx_slash_preview
        sync_width_editor(settings)
        if slash_invalid_width(settings):
            self.report({"WARNING"}, "宽度过大：请缩窄或增大路径尺寸")
            return {"CANCELLED"}
        if bpy.app.timers.is_registered(flush_slash_preview):
            bpy.app.timers.unregister(flush_slash_preview)
            rebuild_slash_preview(settings, context)
        if _slash_session.get("rebuild") and not settings.allow_rebuild:
            self.report({"WARNING"}, "请勾选「允许重建并重新铺 UV」")
            return {"CANCELLED"}
        target = _slash_session.get("target")
        location = tuple(_slash_session["preview"].location)
        values = slash_values(settings)
        flow = _slash_session.get("gather_material") if settings.gather_keep_material else None
        saved = flow.copy() if flow else None
        speed, playing = settings.gather_speed, settings.gather_playing
        clear_slash_session()
        active = context.view_layer.objects.active
        if target:
            context.view_layer.objects.active = target
        result = bpy.ops.object.uvfx_slash("EXEC_DEFAULT", edit_existing=target is not None,
                                           allow_rebuild=settings.allow_rebuild, **values)
        if "FINISHED" in result:
            if not target:
                context.object.location = location
            if saved:
                save_gather_material(context, context.object, saved, speed, playing)
        elif saved:
            bpy.data.materials.remove(saved)
        if target:
            context.view_layer.objects.active = active
        return result


class OBJECT_OT_uvfx_slash(bpy.types.Operator):
    bl_idname = "object.uvfx_slash"
    bl_label = "刀光网格"
    bl_options = {"UNDO"}

    edit_existing: bpy.props.BoolProperty(options={"HIDDEN", "SKIP_SAVE"})
    style: bpy.props.EnumProperty(name="形状", items=(
        ("ARC", "弧形", ""), ("ELBOW", "L 形", ""), ("STEP", "Z 形折线", ""),
        ("LIGHTNING", "闪电", ""),
        ("FUNNEL", "漏斗壳", ""), ("HELIX", "螺旋带", ""), ("GATHER", "聚气", ""),
    ))
    radius: bpy.props.FloatProperty(name="中心线半径", default=1, min=0.001, step=1)
    arc: bpy.props.FloatProperty(name="弧度", subtype="ANGLE", default=math.radians(220),
                                 min=0.001, max=math.radians(359))
    arc_custom: bpy.props.BoolProperty(name="贝塞尔曲线")
    arc_path: bpy.props.StringProperty(options={"HIDDEN"})
    arc_offsets: bpy.props.FloatVectorProperty(
        name="半径偏移 (%)", size=5, min=-95, max=300,
        description="相对中心线半径的百分比，负值向内收，正值向外扩", precision=1, step=50,
    )
    length: bpy.props.FloatProperty(name="横向长度", default=2, min=0.001, step=1)
    rise: bpy.props.FloatProperty(name="纵向高度", default=1, min=0.001, step=1)
    segments: bpy.props.IntProperty(name="长度分段", default=40, min=3, max=256)
    rows: bpy.props.IntProperty(name="宽度分段", default=3, min=1, max=32)
    head_width: bpy.props.FloatProperty(name="头", default=0.50, min=0.001, step=1)
    width_mode: bpy.props.EnumProperty(name="宽度插值", items=_WIDTH_MODES, default="SMOOTH")
    width_scale: bpy.props.FloatProperty(name="最大宽度", default=0.5, min=0.001, step=1)
    width_data: bpy.props.StringProperty(options={"HIDDEN"})
    middle_width: bpy.props.FloatProperty(name="中", default=0.32, min=0.001, step=1)
    tail_width: bpy.props.FloatProperty(name="尾", default=0.025, min=0.001, step=1)
    thickness: bpy.props.FloatProperty(name="厚度", default=0, min=0, step=1)
    jaggedness: bpy.props.FloatProperty(name="折线振幅", default=0.18, min=0, step=1)
    seed: bpy.props.IntProperty(name="主形种子", default=0, min=0)
    detail_seed: bpy.props.IntProperty(name="细节种子", default=0, min=0)
    main_bends: bpy.props.IntProperty(name="大折角数", default=2, min=1, max=12)
    lock_main: bpy.props.BoolProperty(name="锁主形")
    height: bpy.props.FloatProperty(name="高度", default=2, min=0.01, step=1)
    base_radius: bpy.props.FloatProperty(name="底部", default=0.12, min=0.001, step=1)
    waist_radius: bpy.props.FloatProperty(name="腰部", default=0.30, min=0.001, step=1)
    top_radius: bpy.props.FloatProperty(name="顶部", default=0.90, min=0.001, step=1)
    turns: bpy.props.FloatProperty(name="圈数", default=1.5, min=0.125, max=16, step=1)
    funnel_twist: bpy.props.FloatProperty(name="扭转圈数", default=0, min=-4, max=4, step=1)
    ribbon_width: bpy.props.FloatProperty(name="带宽", default=0.24, min=0.001, step=1)
    ribbon_tilt: bpy.props.FloatProperty(name="面片倾斜", subtype="ANGLE",
                                         min=-math.pi / 2, max=math.pi / 2,
                                         description="0° 竖立，±90° 沿半径横铺")
    gather_count: bpy.props.IntProperty(name="风带组数", default=12, min=1, max=64)
    gather_variation: bpy.props.FloatProperty(name="形状随机", default=0.8, min=0, max=1, subtype="FACTOR")
    gather_direction: bpy.props.EnumProperty(name="路径走向", items=_GATHER_DIRECTIONS, default="MIXED")
    gather_width_variation: bpy.props.FloatProperty(name="带宽随机", default=0.45, min=0, max=1, subtype="FACTOR")
    gather_bake_phase: bpy.props.BoolProperty(name="随机偏移写入 UV", default=True)
    gather_keep_material: bpy.props.BoolProperty(name="保存流动材质", default=True)
    gather_atlas: bpy.props.BoolProperty(name="按风带排布")
    gather_atlas_axis: bpy.props.EnumProperty(name="方向", items=_GATHER_ATLAS_AXES, default="V")
    gather_atlas_seed: bpy.props.IntProperty(name="UV 种子", min=0)
    gather_atlas_spread: bpy.props.FloatProperty(name="UV 错落", default=1.0, min=0, max=2)
    gather_atlas_tiles: bpy.props.IntProperty(name="带宽平铺数", default=10, min=1, max=256)
    gather_atlas_stack: bpy.props.BoolProperty(name="叠成一行")
    ribbon_cross: bpy.props.BoolProperty(name="十字面片",
                                        description="增加一条沿同一路径、横向与主带垂直的面片")
    allow_rebuild: bpy.props.BoolProperty(name="允许重建并重新铺 UV", options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def invoke(self, context, event):
        if _slash_session:
            self.report({"INFO"}, "请先确认或取消当前刀光预览")
            return {"CANCELLED"}
        obj = context.object if self.edit_existing else None
        values = obj.get("uvfx_slash") if obj and obj.type == "MESH" else None
        if self.edit_existing and (not values or obj.data.shape_keys):
            self.report({"WARNING"}, "请选择没有形态键的刀光网格")
            return {"CANCELLED"}
        settings = context.window_manager.uvfx_slash_preview
        settings.property_unset("free_arc_z")
        for field in _SLASH_FIELDS:
            settings.property_unset(field)
            if values and field in values:
                setattr(settings, field, values[field])
        if (values and "width_mode" not in values) or (not values and self.style == "LIGHTNING"):
            settings.width_mode = "LINEAR"
        if values and values["style"] == "GATHER":
            if "gather_direction" not in values:
                settings.gather_direction = "FORWARD"
            if "gather_width_variation" not in values:
                settings.gather_width_variation = 0.0
            if "gather_bake_phase" not in values:
                settings.gather_bake_phase = False
            if "gather_atlas_seed" not in values and settings.gather_atlas:
                settings.gather_atlas_seed = obj.data.get(_GATHER_ATLAS_SEED, settings.seed)
        if values and values["style"] == "FUNNEL" and "funnel_twist" not in values:
            settings.funnel_twist = values["turns"]
        if not values and self.style == "ARC":
            settings.arc_custom = True
        if not values and self.style == "LIGHTNING":
            settings.style = "LIGHTNING"
            settings.segments = 12
            settings.rows = 1
            settings.head_width = 0.015
            settings.middle_width = 0.10
            settings.tail_width = 0.015
        if not values and self.style in _TORNADO_STYLES:
            settings.style = self.style
            settings.segments = 24 if self.style == "FUNNEL" else 48
            settings.rows = 8 if self.style == "FUNNEL" else 3
        if not values and self.style == "GATHER":
            settings.style = "GATHER"
            settings.segments = 20
            settings.rows = 1
            settings.radius = 2.0
            settings.arc = math.radians(105)
            settings.ribbon_width = 0.25
            settings.height = 0.75
            settings.ribbon_cross = True
        settings.allow_rebuild = False
        settings.gather_playing = False
        saved_material = saved_gather_material(obj) if settings.style == "GATHER" else None
        if saved_material:
            settings.gather_image = saved_material.node_tree.nodes["UVFX Gather Image"].image
            settings.gather_speed = saved_material["uvfx_gather_speed"]
        source = obj.data if obj else None
        uv_name = slash_preview_source(obj, source)
        mesh, same_topology = slash_mesh(settings, source, uv_name)
        if obj and settings.style != "GATHER":
            preview = obj.copy()
            preview.data = mesh
            preview.name = f"{obj.name} Preview"
        else:
            preview = bpy.data.objects.new(f"{mesh.name} Preview", mesh)
        context.collection.objects.link(preview)
        if obj:
            preview.matrix_world = obj.matrix_world
        else:
            preview.location = context.scene.cursor.location
        preview.hide_select = True
        preview.hide_render = True
        preview.show_in_front = obj is None
        preview.show_wire = obj is None
        _slash_session.update(preview=preview, target=obj, rebuild=source is not None and not same_topology)
        if settings.style == "GATHER":
            preview.show_wire = False
            preview.show_in_front = False
            attach_gather_preview(mesh, settings, uv_name)
            if context.area and context.area.type == "VIEW_3D" and context.space_data.shading.type not in {"MATERIAL", "RENDERED"}:
                context.space_data.shading.type = "MATERIAL"
            if saved_material:
                clock = saved_material.node_tree.nodes["UVFX Gather Time"].outputs[0]
                _slash_session["gather_material"].node_tree.nodes["UVFX Gather Time"].outputs[0].default_value = clock.default_value % 1.0
            settings.gather_playing = bool(saved_material.get("uvfx_gather_playing", True)) if saved_material else True
        if obj and not obj.hide_get():
            _slash_session.update(view_layer=context.view_layer, selected=obj.select_get())
            obj.hide_set(True)
        if context.area:
            context.area.tag_redraw()
        return {"FINISHED"}

    @staticmethod
    def source_name(mesh):
        return mesh.uv_layers.active.name if mesh and mesh.uv_layers.active else "UVMap"

    def execute(self, context):
        obj = context.object if self.edit_existing else None
        if self.edit_existing and (not obj or obj.type != "MESH" or not obj.get("uvfx_slash") or obj.data.shape_keys):
            return {"CANCELLED"}
        if slash_invalid_width(self):
            self.report({"WARNING"}, "宽度过大：请缩窄或增大路径尺寸")
            return {"CANCELLED"}
        original = obj.data if obj else None
        mesh, same_topology = slash_mesh(self, original, slash_preview_source(obj, original))
        if obj and not same_topology and not self.allow_rebuild:
            bpy.data.meshes.remove(mesh)
            self.report({"WARNING"}, "请勾选「允许重建并重新铺 UV」")
            return {"CANCELLED"}
        if obj:
            obj.data = mesh
            if original.users == 0:
                bpy.data.meshes.remove(original)
            if not same_topology:
                effect = active_effect(context)
                if effect:
                    parameter_set(effect, "Source UV", mesh.uv_layers.active.name)
        else:
            obj = bpy.data.objects.new(mesh.name, mesh)
            context.collection.objects.link(obj)
            obj.location = context.scene.cursor.location
            for selected in context.selected_objects:
                selected.select_set(False)
            obj.select_set(True)
            context.view_layer.objects.active = obj
            add_modifier(obj, mesh.uv_layers.active.name, "UV_Effects", "V")
        if self.style == "GATHER" and self.gather_atlas:
            modifier = active_effect(context)
            if modifier:
                configure_gather_atlas_curve(modifier, mesh[_GATHER_ATLAS_UV])
                modifier.show_in_editmode = True
        obj["uvfx_slash"] = slash_values(self)
        return {"FINISHED"}


class OBJECT_OT_uvfx_lightning_next(bpy.types.Operator):
    bl_idname = "object.uvfx_lightning_next"
    bl_label = "换一个形状"

    uv_layout: bpy.props.BoolProperty(options={"SKIP_SAVE"})

    def execute(self, context):
        settings = context.window_manager.uvfx_slash_preview
        if not _slash_session or settings.style not in {"LIGHTNING", "GATHER"}:
            return {"CANCELLED"}
        if self.uv_layout:
            if settings.style != "GATHER" or not settings.gather_atlas:
                return {"CANCELLED"}
            field = "gather_atlas_seed"
        else:
            field = "detail_seed" if settings.style == "LIGHTNING" and settings.lock_main else "seed"
        setattr(settings, field, (getattr(settings, field) + 1) % 2147483648)
        return {"FINISHED"}


def effect_mesh_counts(settings):
    if settings.style == "GATHER":
        count = settings.gather_count * (2 if settings.ribbon_cross else 1)
        return tuple(value * count for value in strip_mesh_counts(settings.segments, settings.rows))
    if settings.style == "FUNNEL":
        counts = strip_mesh_counts(settings.segments, settings.rows, closed=True)
        return tuple(v * 2 for v in counts) if settings.ribbon_cross else counts
    if settings.style == "HELIX":
        segments = max(settings.segments, math.ceil(settings.turns * 4))
        counts = strip_mesh_counts(segments, settings.rows)
        return tuple(count * 2 for count in counts) if settings.ribbon_cross else counts
    vertices, polygons, triangles = strip_mesh_counts(settings.segments, settings.rows)
    if settings.thickness > 0:
        wall_faces = 2 * (settings.segments + settings.rows)
        vertices, polygons, triangles = 2 * vertices, 2 * polygons + wall_faces, 2 * triangles + 2 * wall_faces
    counts = vertices, polygons, triangles
    return tuple(v * 2 for v in counts) if settings.ribbon_cross else counts


def draw_slash_settings(layout, settings):
    lightning = settings.style == "LIGHTNING"
    tornado = settings.style in _TORNADO_STYLES
    label = _GRID_STYLE_LABELS.get(settings.style, "刀光")
    layout.label(text=("重调" if _slash_session.get("target") else "新建") + label, icon="MESH_DATA")
    if settings.style == "GATHER":
        draw_gather_settings(layout, settings)
        return
    if tornado:
        row = layout.row(align=True)
        row.prop_enum(settings, "style", "FUNNEL")
        row.prop_enum(settings, "style", "HELIX")
        row = layout.row(align=True)
        row.prop(settings, "height")
        row.prop(settings, "funnel_twist" if settings.style == "FUNNEL" else "turns")
        if settings.style == "HELIX":
            row.prop(settings, "ribbon_width")
            ribbons = layout.row(align=True)
            ribbons.prop(settings, "ribbon_tilt")
            ribbons.prop(settings, "ribbon_cross")
        else:
            row = layout.row(align=True)
            row.prop(settings, "ribbon_cross")
            if settings.ribbon_cross:
                row.prop(settings, "ribbon_width", text="腰环宽度")
        profile = layout.box()
        profile.label(text="半径轮廓")
        row = profile.row(align=True)
        for field in ("base_radius", "waist_radius", "top_radius"):
            row.prop(settings, field)
        row = layout.row(align=True)
        row.prop(settings, "segments", text="周向分段" if settings.style == "FUNNEL" else "路径分段")
        row.prop(settings, "rows", text="高度分段" if settings.style == "FUNNEL" else "宽度分段")
        layout.label(text="U：绕圈 · V：底 → 顶" if settings.style == "FUNNEL" else "U：沿螺旋上升 · V：横跨带宽")
    elif not lightning:
        row = layout.row(align=True)
        row.enabled = "curve" not in _slash_session
        for style in ("ARC", "ELBOW", "STEP"):
            row.prop_enum(settings, "style", style)
    if not tornado:
        row = layout.row(align=True)
        row.enabled = "curve" not in _slash_session
        dimensions = ("length", "jaggedness") if lightning else (
            ("radius", "arc") if settings.style == "ARC" else ("length", "rise")
        )
        for field in dimensions:
            if field != "arc" or not (settings.arc_custom and settings.arc_path):
                row.prop(settings, field)
        if settings.style == "ARC":
            layout.prop(settings, "free_arc_z")
            if _slash_session.get("curve"):
                if bpy.context.mode == "OBJECT":
                    layout.operator("object.uvfx_arc_edit", text="继续编辑样条线", icon="CURVE_BEZCURVE")
                else:
                    layout.prop(settings, "highlight_arc")
                    layout.label(text="G 移动 · V 手柄 · E 挤出 · Ctrl Z 撤销")
                if _slash_session.get("invalid"):
                    layout.label(text="请保留一条开放贝塞尔曲线，至少两个点", icon="ERROR")
            else:
                layout.operator("object.uvfx_arc_edit", text="编辑样条线", icon="CURVE_BEZCURVE")
        if lightning:
            variation = layout.box()
            row = variation.row(align=True)
            bends = row.row(align=True)
            bends.enabled = not settings.lock_main
            bends.prop(settings, "main_bends")
            row.prop(settings, "lock_main")
            row.operator(OBJECT_OT_uvfx_lightning_next.bl_idname, text="换一个")
            row = variation.row(align=True)
            main_seed = row.row(align=True)
            main_seed.enabled = not settings.lock_main
            main_seed.prop(settings, "seed")
            row.prop(settings, "detail_seed")
            if settings.main_bends >= settings.segments:
                variation.label(text=f"当前最多 {settings.segments - 1} 个大折角；可增加长度分段", icon="INFO")
            elif settings.segments == settings.main_bends + 1:
                variation.label(text="增加长度分段才能看到更多细节", icon="INFO")
        row = layout.row(align=True)
        row.prop(settings, "segments")
        row.prop(settings, "rows")
        profile = layout.box()
        profile.label(text="宽度轮廓 · 从头到尾")
        profile.row(align=True).prop(settings, "width_mode", expand=True)
        if settings.width_mode == "CUSTOM":
            profile.prop(settings, "width_scale")
            node = width_editor()
            if node is not None:
                profile.template_curve_mapping(node, "mapping")
        else:
            row = profile.row(align=True)
            for field in ("head_width", "middle_width", "tail_width"):
                row.prop(settings, field)
        layout.prop(settings, "ribbon_cross")
        layout.prop(settings, "thickness")
    if slash_invalid_width(settings):
        message = "带宽需小于每圈升高量（高度 ÷ 圈数）" if tornado else "宽度过大：请缩窄或增大路径尺寸"
        if settings.style == "ARC" and settings.arc_custom and settings.arc_path:
            message = "曲线方向无效，请拉开重叠的控制点"
        layout.label(text=message, icon="ERROR")
    else:
        draw_uvfx_mesh_stats(layout, *effect_mesh_counts(settings))
    if _slash_session.get("rebuild"):
        layout.label(text="拓扑变化会重新铺 UV，且不转移顶点色", icon="ERROR")
        layout.prop(settings, "allow_rebuild")
    if not tornado:
        layout.label(text="U：头 → 尾 · V：横跨网格")
    buttons = layout.row(align=True)
    buttons.operator(OBJECT_OT_uvfx_slash_finish.bl_idname, text="确认", icon="CHECKMARK").apply = True
    buttons.operator(OBJECT_OT_uvfx_slash_finish.bl_idname, text="取消", icon="X").apply = False


def draw_gather_settings(layout, settings):
    row = layout.row(align=True)
    row.prop(settings, "gather_count")
    row.prop(settings, "gather_variation")
    layout.prop(settings, "gather_direction")
    row = layout.row(align=True)
    row.prop(settings, "seed", text="种子")
    row.operator(OBJECT_OT_uvfx_lightning_next.bl_idname, text="换一个")
    row = layout.row(align=True)
    row.prop(settings, "radius", text="外圈半径")
    row.prop(settings, "arc", text="收拢弯度")
    row.prop(settings, "height", text="高度散布")
    row = layout.row(align=True)
    row.prop(settings, "ribbon_width")
    row.prop(settings, "gather_width_variation")
    row = layout.row(align=True)
    row.prop(settings, "segments", text="路径分段")
    row.prop(settings, "rows")
    row.prop(settings, "ribbon_cross")

    flow = layout.box()
    flow.prop(settings, "gather_atlas")
    if settings.gather_atlas:
        flow.row(align=True).prop(settings, "gather_atlas_axis", expand=True)
        row = flow.row(align=True)
        row.prop(settings, "gather_atlas_stack")
        tiles = row.row(align=True)
        tiles.enabled = not settings.gather_atlas_stack
        tiles.prop(settings, "gather_atlas_tiles")
        row = flow.row(align=True)
        row.prop(settings, "gather_atlas_seed")
        row.operator(OBJECT_OT_uvfx_lightning_next.bl_idname, text="换排布").uv_layout = True
        flow.prop(settings, "gather_atlas_spread", slider=True)
    else:
        flow.prop(settings, "gather_bake_phase")
    flow.label(text="UV 流动预览", icon="IMAGE_DATA")
    flow.prop(settings, "gather_image", text="贴图")
    row = flow.row(align=True)
    row.prop(settings, "gather_speed")
    row.prop(settings, "gather_playing", text="暂停" if settings.gather_playing else "播放",
             icon="PAUSE" if settings.gather_playing else "PLAY", toggle=True)
    row.operator(OBJECT_OT_uvfx_gather_reset.bl_idname, text="归零")
    flow.prop(settings, "gather_keep_material")
    flow.label(text="正值向中心流动，保存后可在时间轴播放")

    draw_uvfx_mesh_stats(layout, *effect_mesh_counts(settings))
    if _slash_session.get("rebuild"):
        layout.label(text="拓扑变化会重新铺 UV，且不转移顶点色", icon="ERROR")
        layout.prop(settings, "allow_rebuild")
    buttons = layout.row(align=True)
    buttons.operator(OBJECT_OT_uvfx_slash_finish.bl_idname, text="确认", icon="CHECKMARK").apply = True
    buttons.operator(OBJECT_OT_uvfx_slash_finish.bl_idname, text="取消", icon="X").apply = False


class VIEW3D_PT_uvfx_mesh(bpy.types.Panel):
    bl_label = "特效网格"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"
    bl_order = 10

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        button = row.row(align=True)
        button.enabled = _update_job is None
        label = "检查更新" if _update_job is None else "正在检查"
        button.operator(OBJECT_OT_uvfx_update.bl_idname, text=label, icon="FILE_REFRESH")
        row.label(text=".".join(map(str, bl_info["version"])))
        settings = context.window_manager.uvfx_slash_preview
        if _slash_session:
            draw_slash_settings(layout.box(), settings)
            return
        row = layout.row(align=True)
        row.enabled = context.mode == "OBJECT"
        for shape, label in (("RING", "新建环片"), ("STRIP", "新建条带")):
            create = row.operator(OBJECT_OT_uvfx_mesh.bl_idname, text=label)
            create.shape = shape
            create.edit_existing = False
        if context.object and context.object.get("uvfx_mesh"):
            layout.operator(OBJECT_OT_uvfx_mesh.bl_idname, text="重设尺寸与分段").edit_existing = True
        slash = layout.row(align=True)
        slash.operator_context = "INVOKE_DEFAULT"
        slash.operator(OBJECT_OT_uvfx_slash.bl_idname, text="新建刀光", icon="ADD").edit_existing = False
        lightning = slash.operator(OBJECT_OT_uvfx_slash.bl_idname, text="新建闪电", icon="ADD")
        lightning.edit_existing = False
        lightning.style = "LIGHTNING"
        tornado = slash.operator(OBJECT_OT_uvfx_slash.bl_idname, text="新建龙卷", icon="ADD")
        tornado.edit_existing = False
        tornado.style = "FUNNEL"
        gather = layout.row(align=True)
        gather.operator_context = "INVOKE_DEFAULT"
        create_gather = gather.operator(OBJECT_OT_uvfx_slash.bl_idname, text="新建聚气", icon="ADD")
        create_gather.style = "GATHER"
        create_gather.edit_existing = False
        if context.object and context.object.get("uvfx_slash"):
            label = "重调" + _GRID_STYLE_LABELS.get(context.object["uvfx_slash"]["style"], "刀光")
            slash.operator(OBJECT_OT_uvfx_slash.bl_idname, text=label).edit_existing = True



class VIEW3D_PT_uvfx_vertex_color(bpy.types.Panel):
    bl_label = "顶点色"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"
    bl_order = 30
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.window_manager
        row = self.layout.row(align=True)
        row.prop(settings, "uvfx_vertex_alpha", text="顶点 Alpha 预览")
        slider = row.row()
        slider.enabled = context.mode == "EDIT_MESH"
        slider.prop(settings, "uvfx_selected_alpha", text="所选 Alpha", slider=True)
        if context.mode != "EDIT_MESH":
            self.layout.label(text="进入编辑模式，选择要修改的顶点")


_seam_handle = None
_arc_handle = None


def face_uv_topology(editable):
    import hashlib

    editable.verts.index_update()
    topology = tuple(tuple(loop.vert.index for loop in face.loops) for face in editable.faces)
    return hashlib.sha256(repr(topology).encode("ascii")).hexdigest()


def refresh_face_uv(context, mesh, name):
    import bmesh

    bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
    modifier = active_effect(context)
    if modifier:
        target = parameter_get(modifier, "Output UV")
        if target != name:
            parameter_set(modifier, "Source UV", name)
        modifier.show_in_editmode = True
    context.edit_object.update_tag()
    if context.screen:
        for area in context.screen.areas:
            if area.type in {"IMAGE_EDITOR", "VIEW_3D"}:
                area.tag_redraw()


class OBJECT_OT_uvfx_restore_face_uv(bpy.types.Operator):
    bl_idname = "object.uvfx_restore_face_uv"
    bl_label = "恢复原始 UV"
    bl_options = {"UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def execute(self, context):
        import bmesh

        mesh = context.edit_object.data
        editable = bmesh.from_edit_mesh(mesh)
        layer = editable.loops.layers.uv.active
        name = layer.name if layer else None
        backups = mesh.get("_uvfx_face_uv_backup")
        backup = backups.get(name) if name and backups else None
        if not backup:
            self.report({"INFO"}, "当前 UV 层没有逐面修改备份")
            return {"CANCELLED"}
        if backup["topology"] != face_uv_topology(editable):
            self.report({"WARNING"}, "拓扑已变化，无法安全恢复 UV")
            return {"CANCELLED"}
        coords = iter(backup["coords"])
        for face in editable.faces:
            for loop in face.loops:
                loop[layer].uv = (next(coords), next(coords))
        refresh_face_uv(context, mesh, name)
        return {"FINISHED"}


_UV_LAYOUT_MODES = {"LINEAR", "RADIAL", "POLAR", "RANDOM"}


def shuffle_uv_slots(faces, seed):
    import random

    bounds = []
    for index, coords in faces.items():
        min_u = min(u for u, _ in coords)
        max_u = max(u for u, _ in coords)
        min_v = min(v for _, v in coords)
        max_v = max(v for _, v in coords)
        bounds.append((min_u, max_u, min_v, max_v, index))

    tolerance = 1e-7
    first = bounds[0]
    width, height = first[1] - first[0], first[3] - first[2]
    if min(width, height) <= tolerance:
        return None

    active = []
    for left, right, bottom, top, _ in sorted(bounds):
        if abs(right - left - width) > tolerance or abs(top - bottom - height) > tolerance:
            return None
        active = [(edge, low, high) for edge, low, high in active if edge - left > tolerance]
        if any(min(top, high) - max(bottom, low) > tolerance for _, low, high in active):
            return None
        active.append((right, bottom, top))

    slots = bounds.copy()
    random.Random(seed).shuffle(slots)
    return {index: [(target[0] + (u - left) / (right - left) * (target[1] - target[0]),
                     target[2] + (v - bottom) / (top - bottom) * (target[3] - target[2]))
                    for u, v in faces[index]]
            for (left, right, bottom, top, index), target in zip(bounds, slots)}


def build_uv_layout(operator, faces, face_vertices=None):
    mode = operator.operation
    if mode == "RANDOM":
        if operator.random_mode == "SHUFFLE":
            return shuffle_uv_slots(faces, operator.seed)
        import random

        def sample(index):
            generator = random.Random((operator.seed << 32) ^ index)
            return generator.random(), generator.random()

        result = {}
        for index, coords in faces.items():
            if operator.random_mode == "VERTEX":
                result[index] = [sample(vertex) for vertex in face_vertices[index]]
            elif operator.random_mode == "FACE_POINT":
                result[index] = [sample(index)] * len(coords)
            else:
                target_u, target_v = sample(index)
                center_u = sum(u for u, _ in coords) / len(coords)
                center_v = sum(v for _, v in coords) / len(coords)
                result[index] = [(u + target_u - center_u, v + target_v - center_v)
                                 for u, v in coords]
        return result

    points = [point for coords in faces.values() for point in coords]
    lower = tuple(min(point[axis] for point in points) for axis in range(2))
    upper = tuple(max(point[axis] for point in points) for axis in range(2))
    center = tuple(operator.layout_center) if operator.use_custom_center else (
        (lower[0] + upper[0]) / 2, (lower[1] + upper[1]) / 2
    )
    radius = max(math.dist(point, center) for point in points) if mode != "LINEAR" else 0.0
    sweep_axis = 0 if operator.sweep_direction in {"RIGHT", "LEFT"} else 1
    span = upper[sweep_axis] - lower[sweep_axis]
    flip = operator.sweep_direction in {"LEFT", "DOWN"} if mode == "LINEAR" else operator.reverse_sweep
    output_axis = 0 if operator.sweep_channel == "U" else 1

    def phase(point):
        if mode == "LINEAR":
            value = (point[sweep_axis] - lower[sweep_axis]) / span if span > 1e-10 else 0.0
        else:
            value = math.dist(point, center) / radius if radius > 1e-10 else 0.0
        return 1.0 - value if flip else value

    result = {}
    for index, coords in faces.items():
        face_center = tuple(sum(point[axis] for point in coords) / len(coords) for axis in range(2))
        if mode == "POLAR":
            def angle(point):
                turns = (math.atan2(point[1] - center[1], point[0] - center[0]) - operator.start_angle) / math.tau
                return (-turns if operator.reverse_sweep else turns) % 1.0

            anchor = angle(face_center)
            polar = []
            for point in coords:
                distance = math.dist(point, center)
                turns = anchor if distance <= 1e-10 else angle(point)
                turns = anchor + (turns - anchor + 0.5) % 1.0 - 0.5
                polar.append((turns, distance / radius if radius > 1e-10 else 0.0))
            result[index] = polar
        else:
            constant = phase(face_center) if operator.per_face_phase else None
            values = [phase(point) if constant is None else constant for point in coords]
            result[index] = [(value, point[1]) if output_axis == 0 else (point[0], value)
                             for point, value in zip(coords, values)]
    return result


class OBJECT_OT_uvfx_face_uv(bpy.types.Operator):
    bl_idname = "object.uvfx_face_uv"
    bl_label = "处理所选面 UV"
    bl_options = {"REGISTER", "UNDO"}

    operation: bpy.props.EnumProperty(name="模式", items=(
        ("SCALE", "按面缩放", "围绕每个面的 UV 中心缩放"),
        ("FILL", "每面铺满", "将每个面的 UV 包围盒映射到 0–1"),
        ("POINT", "每面压成点", "收拢到各面自己的 UV 中心"),
        ("MOVE", "移动选区", "平移选中面的 UV"),
        ("ROTATE", "旋转选区", "围绕选区中心旋转"),
        ("GROUP_SCALE", "缩放选区", "围绕选区中心整体缩放"),
        ("LINEAR", "直线扫描", "沿指定方向将 0–1 的进度写入 U 或 V"),
        ("RADIAL", "径向扫描", "由中心向外将 0–1 的进度写入 U 或 V"),
        ("POLAR", "极坐标", "U 为角度，V 为到中心的距离"),
        ("RANDOM", "随机排布", "可按面保形、按面压点或按顶点随机"),
    ))
    sweep_direction: bpy.props.EnumProperty(name="方向", default="RIGHT", items=(
        ("RIGHT", "左 → 右", ""), ("LEFT", "右 → 左", ""),
        ("DOWN", "上 → 下", ""), ("UP", "下 → 上", ""),
    ))
    sweep_channel: bpy.props.EnumProperty(name="写入轴", default="U", items=(("U", "U", ""), ("V", "V", "")))
    per_face_phase: bpy.props.BoolProperty(name="逐面定值", description="同一面写入同一个进度值，适合阵列逐格触发")
    reverse_sweep: bpy.props.BoolProperty(name="反向")
    use_custom_center: bpy.props.BoolProperty(name="自定义中心")
    layout_center: bpy.props.FloatVectorProperty(name="中心 U/V", size=2, default=(0.5, 0.5), step=1)
    start_angle: bpy.props.FloatProperty(name="起始角度", subtype="ANGLE")
    seed: bpy.props.IntProperty(name="随机种子", default=0, min=0)
    random_mode: bpy.props.EnumProperty(name="随机方式", default="FACE_SHAPE", items=(
        ("FACE_SHAPE", "逐面保形", "每个面整体移动到随机位置，保留 UV 形状与尺寸"),
        ("FACE_POINT", "逐面压点", "每个面收拢成一个随机 UV 点"),
        ("VERTEX", "逐顶点", "每个网格顶点一个随机位置，所选面共享的顶点保持一致"),
        ("SHUFFLE", "随机换格（不重叠）", "打乱等尺寸 UV 格位，不改变整体排布"),
    ))
    pivot: bpy.props.EnumProperty(name="锚点", default="SELECTION", items=(
        ("SELECTION", "选区中心", ""),
        ("BOUNDS", "选区包围盒中心", ""),
        ("TILE", "UV 格中心 (0.5, 0.5)", ""),
        ("ORIGIN", "UV 原点 (0, 0)", ""),
        ("FACE", "各面中心", ""),
        ("CUSTOM", "自定义 U/V", ""),
    ))
    pivot_uv: bpy.props.FloatVectorProperty(name="锚点 U/V", size=2, default=(0.5, 0.5), step=1)
    interactive: bpy.props.BoolProperty(options={"HIDDEN", "SKIP_SAVE"})
    translation: bpy.props.FloatVectorProperty(name="位移 U/V", size=2, step=1)
    angle: bpy.props.FloatProperty(name="旋转角度", subtype="ANGLE")
    scale: bpy.props.FloatVectorProperty(name="缩放 U/V", size=2, default=(1.0, 1.0), min=0, step=1)

    linked: bpy.props.BoolProperty(name="联动 U/V", default=True)
    uniform_scale: bpy.props.FloatProperty(name="统一缩放", default=1.0, min=0, step=1)

    @classmethod
    def poll(cls, context):
        return context.mode == "EDIT_MESH"

    def invoke(self, context, event):
        import bmesh

        mesh = context.edit_object.data
        editable = bmesh.from_edit_mesh(mesh)
        layer = editable.loops.layers.uv.active
        if not layer or not any(face.select and not face.hide for face in editable.faces):
            self.report({"WARNING"}, "请先选面，并确认当前网格有 UV")
            return {"CANCELLED"}
        self._baseline = {index: [tuple(loop[layer].uv) for loop in face.loops]
                          for index, face in enumerate(editable.faces) if face.select and not face.hide}
        self._mesh = mesh
        self._layer_name = layer.name
        if self.interactive:
            self.translation = (0.0, 0.0)
            self.angle = 0.0
            self.scale = (1.0, 1.0)
            self.linked = False
            self._mouse_start = (event.mouse_x, event.mouse_y)
            self._axis = None
            context.area.header_text_set("UV：移动鼠标 · X/Y 限轴（移动/缩放） · 左键确认 · Esc 取消")
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        return context.window_manager.invoke_props_dialog(self, title={
            "MOVE": "移动 UV", "ROTATE": "旋转 UV", "GROUP_SCALE": "缩放 UV",
            "LINEAR": "直线扫描", "RADIAL": "径向扫描", "POLAR": "极坐标 UV", "RANDOM": "随机排布",
        }.get(self.operation, self.bl_label))

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            context.area.header_text_set(None)
            self.cancel(context)
            return {"CANCELLED"}
        if event.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            context.area.header_text_set(None)
            return self.execute(context)
        if event.value == "PRESS" and event.type in {"X", "Y"} and self.operation != "ROTATE":
            self._axis = None if self._axis == event.type else event.type
        elif event.type != "MOUSEMOVE":
            return {"RUNNING_MODAL"}
        delta_x = (event.mouse_x - self._mouse_start[0]) / 270
        delta_y = (event.mouse_y - self._mouse_start[1]) / 270
        if self.operation == "MOVE":
            self.translation = (delta_x if self._axis != "Y" else 0.0,
                                delta_y if self._axis != "X" else 0.0)
        elif self.operation == "ROTATE":
            self.angle = delta_x * math.pi
        else:
            factor = max(0.0, 1.0 + delta_x)
            self.scale = (factor if self._axis != "Y" else 1.0,
                          factor if self._axis != "X" else 1.0)
        self.check(context)
        return {"RUNNING_MODAL"}

    def restore_dialog_uv(self):
        import bmesh

        mesh = getattr(self, "_mesh", None)
        baseline = getattr(self, "_baseline", None)
        self._mesh = None
        self._baseline = None
        if mesh is None or baseline is None:
            return
        try:
            if not mesh.is_editmode:
                return
            editable = bmesh.from_edit_mesh(mesh)
        except ReferenceError:
            return
        layer = editable.loops.layers.uv.get(self._layer_name)
        if layer:
            for index, face in enumerate(editable.faces):
                coords = baseline.get(index)
                if coords:
                    for loop, coord in zip(face.loops, coords):
                        loop[layer].uv = coord
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)

    def check(self, context):
        self.apply_uv(context, preview=True)
        return True

    def cancel(self, context):
        self.restore_dialog_uv()
        if context.edit_object:
            context.edit_object.update_tag()
        if context.screen:
            for area in context.screen.areas:
                area.tag_redraw()

    def draw(self, context):
        if self.operation in {"SCALE", "POINT", "FILL"}:
            self.layout.prop(self, "operation")
        if self.operation in {"ROTATE", "GROUP_SCALE"}:
            self.layout.prop(self, "pivot")
            if self.pivot == "CUSTOM":
                self.layout.prop(self, "pivot_uv")
        if self.operation in {"SCALE", "GROUP_SCALE"}:
            self.layout.prop(self, "linked")
            self.layout.prop(self, "uniform_scale" if self.linked else "scale")
        elif self.operation == "MOVE":
            self.layout.prop(self, "translation")
        elif self.operation == "ROTATE":
            self.layout.prop(self, "angle")
        if self.operation == "LINEAR":
            self.layout.prop(self, "sweep_direction")
        if self.operation in {"RADIAL", "POLAR"}:
            row = self.layout.row(align=True)
            row.prop(self, "use_custom_center")
            row.prop(self, "reverse_sweep")
            if self.use_custom_center:
                self.layout.prop(self, "layout_center")
        if self.operation in {"LINEAR", "RADIAL"}:
            row = self.layout.row(align=True)
            row.prop(self, "sweep_channel", expand=True)
            row.prop(self, "per_face_phase")
        if self.operation == "POLAR":
            self.layout.prop(self, "start_angle")
            self.layout.label(text="U：角度 · V：半径；贴图采样建议 Repeat")
        if self.operation == "RANDOM":
            self.layout.prop(self, "random_mode")
            self.layout.prop(self, "seed")
            if self.random_mode == "SHUFFLE":
                self.layout.label(text="需要等尺寸且不重叠的原始格位")
        self.layout.label(text="实时预览 · 取消恢复本次修改")

    def execute(self, context):
        self.restore_dialog_uv()
        return self.apply_uv(context)

    def apply_uv(self, context, preview=False):
        import bmesh

        mesh = context.edit_object.data
        editable = bmesh.from_edit_mesh(mesh)
        input_layer = editable.loops.layers.uv.active
        if input_layer is None:
            self.report({"WARNING"}, "当前网格没有 UV 层")
            return {"CANCELLED"}
        source_name = input_layer.name

        baseline = getattr(self, "_baseline", None) if preview else None
        scale = (self.uniform_scale,) * 2 if self.linked else self.scale
        group_center = (0.0, 0.0)
        if self.operation in {"ROTATE", "GROUP_SCALE"} and self.pivot == "CUSTOM":
            group_center = tuple(self.pivot_uv)
        elif self.operation in {"ROTATE", "GROUP_SCALE"} and self.pivot == "TILE":
            group_center = (0.5, 0.5)
        elif self.operation in {"ROTATE", "GROUP_SCALE"} and self.pivot in {"SELECTION", "BOUNDS"}:
            points = (coord for coords in baseline.values() for coord in coords) if baseline is not None else (
                tuple(loop[input_layer].uv) for face in editable.faces
                if face.select and not face.hide for loop in face.loops
            )
            unique = set(points)
            if unique and self.pivot == "BOUNDS":
                group_center = tuple((min(coord[axis] for coord in unique) +
                                      max(coord[axis] for coord in unique)) / 2 for axis in range(2))
            elif unique:
                group_center = tuple(sum(coord[axis] for coord in unique) / len(unique) for axis in range(2))
        cosine, sine = math.cos(self.angle), math.sin(self.angle)
        selected = baseline if baseline is not None else {
            index: [tuple(loop[input_layer].uv) for loop in face.loops]
            for index, face in enumerate(editable.faces) if face.select and not face.hide
        }
        face_vertices = None
        if self.operation == "RANDOM" and self.random_mode == "VERTEX":
            editable.verts.index_update()
            face_vertices = {index: [loop.vert.index for loop in face.loops]
                             for index, face in enumerate(editable.faces) if index in selected}
        results = build_uv_layout(self, selected, face_vertices) if self.operation in _UV_LAYOUT_MODES and selected else {}
        if results is None:
            if not preview:
                self.report({"WARNING"}, "随机换格需要等尺寸且不重叠的 UV 格位；请先恢复规则 UV")
                return {"CANCELLED"}
            results = selected
        skipped = 0
        for index, coords in (() if self.operation in _UV_LAYOUT_MODES else selected.items()):
            center = tuple(sum(coord[axis] for coord in coords) / len(coords) for axis in range(2))
            if self.operation == "MOVE":
                values = [tuple(coord[axis] + self.translation[axis] for axis in range(2)) for coord in coords]
            elif self.operation == "ROTATE":
                pivot_u, pivot_v = center if self.pivot == "FACE" else group_center
                values = [(pivot_u + (u - pivot_u) * cosine - (v - pivot_v) * sine,
                           pivot_v + (u - pivot_u) * sine + (v - pivot_v) * cosine) for u, v in coords]
            elif self.operation == "POINT":
                values = [center] * len(coords)
            elif self.operation in {"SCALE", "GROUP_SCALE"}:
                if self.operation == "GROUP_SCALE" and self.pivot != "FACE":
                    center = group_center
                values = [tuple(center[axis] + (coord[axis] - center[axis]) * scale[axis]
                                for axis in range(2)) for coord in coords]
            else:
                lower = tuple(min(coord[axis] for coord in coords) for axis in range(2))
                span = tuple(max(coord[axis] for coord in coords) - lower[axis] for axis in range(2))
                if len(coords) != 4 or min(span) < 1e-8:
                    skipped += 1
                    if preview:
                        results[index] = coords
                    continue
                values = [tuple((coord[axis] - lower[axis]) / span[axis] for axis in range(2))
                          for coord in coords]
            results[index] = values

        if not results and preview:
            return {"CANCELLED"}
        if not results:
            self.report({"WARNING"}, "没有可处理的选中面；铺满模式需要非退化四边面")
            return {"CANCELLED"}
        if preview:
            for index, face in enumerate(editable.faces):
                if index in results:
                    for loop, coord in zip(face.loops, results[index]):
                        loop[input_layer].uv = coord
            bmesh.update_edit_mesh(mesh, loop_triangles=False, destructive=False)
            context.edit_object.update_tag()
            if context.screen:
                for area in context.screen.areas:
                    if area.type in {"VIEW_3D", "IMAGE_EDITOR"}:
                        area.tag_redraw()
            return {"FINISHED"}
        backups = mesh.get("_uvfx_face_uv_backup")
        if backups is None:
            mesh["_uvfx_face_uv_backup"] = {}
            backups = mesh["_uvfx_face_uv_backup"]
        signature = face_uv_topology(editable)
        if source_name in backups and backups[source_name]["topology"] != signature:
            self.report({"WARNING"}, "拓扑已变化，旧的逐面 UV 备份不再适用；请先撤销拓扑修改")
            return {"CANCELLED"}
        if source_name not in backups:
            backups[source_name] = {
                "topology": signature,
                "coords": [coordinate for face in editable.faces for loop in face.loops
                           for coordinate in loop[input_layer].uv],
            }
        for index, face in enumerate(editable.faces):
            if index in results:
                for loop, coord in zip(face.loops, results[index]):
                    loop[input_layer].uv = coord
        refresh_face_uv(context, mesh, source_name)
        self.report({"INFO"}, f"已修改 {len(results)} 个面，跳过 {skipped} 个面")
        return {"FINISHED"}


class VIEW3D_PT_uvfx_common_uv(bpy.types.Panel):
    bl_label = "常用 UV 工具"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"
    bl_parent_id = "VIEW3D_PT_uv_effects"
    bl_order = -10
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        if context.mode != "EDIT_MESH":
            layout.label(text="进入编辑模式，选择要处理的面", icon="INFO")
            return

        transform = layout.box()
        transform.label(text="选区变换", icon="ORIENTATION_GLOBAL")
        transform.label(text="Shift+Alt + G / R / S")
        row = transform.row(align=True)
        for operation, label in (("MOVE", "移动"), ("ROTATE", "旋转"), ("GROUP_SCALE", "缩放")):
            row.operator(OBJECT_OT_uvfx_face_uv.bl_idname, text=label).operation = operation

        unwrap = layout.box()
        unwrap.label(text="展开与投影", icon="UV")
        row = unwrap.row(align=True)
        row.operator("uv.unwrap", text="展开")
        row.operator("uv.smart_project", text="智能投影")
        row = unwrap.row(align=True)
        row.operator("uv.project_from_view", text="从视图投影")
        row.operator("uv.follow_active_quads", text="跟随活动四边面")

        reset = layout.box()
        reset.label(text="重置选中面", icon="LOOP_BACK")
        reset.operator("uv.reset", text="重置 UV 坐标")


class VIEW3D_PT_uvfx_layout(bpy.types.Panel):
    bl_label = "UV 排布"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"
    bl_parent_id = "VIEW3D_PT_uv_effects"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        if context.mode != "EDIT_MESH":
            layout.label(text="在编辑模式选中要排布的面", icon="INFO")
            return
        layout.label(text="按当前 UV 位置计算，仅修改所选面")
        row = layout.row(align=True)
        row.operator(OBJECT_OT_uvfx_face_uv.bl_idname, text="直线扫描").operation = "LINEAR"
        row.operator(OBJECT_OT_uvfx_face_uv.bl_idname, text="径向扫描").operation = "RADIAL"
        row = layout.row(align=True)
        row.operator(OBJECT_OT_uvfx_face_uv.bl_idname, text="极坐标").operation = "POLAR"
        row.operator(OBJECT_OT_uvfx_face_uv.bl_idname, text="随机排布").operation = "RANDOM"
        layout.operator(OBJECT_OT_uvfx_restore_face_uv.bl_idname)


class VIEW3D_PT_uvfx_face_uv(bpy.types.Panel):
    bl_label = "逐面 UV"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "UV Effects"
    bl_parent_id = "VIEW3D_PT_uv_effects"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        self.layout.label(text="直接修改当前 UV 层的选中面")
        row = self.layout.row(align=True)
        row.operator(OBJECT_OT_uvfx_face_uv.bl_idname).operation = "SCALE"
        row.operator(OBJECT_OT_uvfx_restore_face_uv.bl_idname)


_UPDATE_REPO = "https://github.com/nnkAiNi/blender-vfx-uv-tools.git"
_UPDATE_RAW = "https://raw.githubusercontent.com/nnkAiNi/blender-vfx-uv-tools/main/uv_effects_modifier.py"
_UPDATE_MAX_BYTES = 2 * 1024 * 1024
_update_job = None


def uvfx_update_block_message():
    if _slash_session:
        return "请先确认或取消当前特效预览，再检查更新"
    wm = bpy.context.window_manager
    if wm is not None and any(window.modal_operators for window in wm.windows):
        return "请先完成当前正在进行的操作，再检查更新"
    return None


def download_uvfx_update():
    import os
    import subprocess
    import tempfile
    from urllib.error import URLError
    from urllib.request import urlopen

    try:
        with urlopen(_UPDATE_RAW, timeout=8) as response:
            return response.read(_UPDATE_MAX_BYTES + 1)
    except (URLError, TimeoutError):
        # Private repositories can be read through the user's existing Git credential helper.
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GCM_INTERACTIVE="Never")
        options = {"env": env, "capture_output": True, "check": True, "timeout": 15,
                   "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
        try:
            with tempfile.TemporaryDirectory(prefix="uvfx-update-") as path:
                subprocess.run(["git", "init", "--bare", "--quiet", path], **options)
                git = ["git", "-C", path]
                subprocess.run([*git, "fetch", "--quiet", "--depth=1", _UPDATE_REPO, "refs/heads/main"], **options)
                return subprocess.run([*git, "show", "FETCH_HEAD:uv_effects_modifier.py"], **options).stdout
        except (OSError, subprocess.SubprocessError):
            raise RuntimeError("无法读取 GitHub 主分支。私有仓库需要本机 Git 已登录并有读取权限。") from None


def uvfx_update_version(source):
    import ast

    if len(source) > _UPDATE_MAX_BYTES:
        raise ValueError("下载的脚本超出大小限制")
    tree = ast.parse(source, filename="uv_effects_modifier.py")
    compile(tree, "uv_effects_modifier.py", "exec")
    info = next((ast.literal_eval(node.value) for node in tree.body if isinstance(node, ast.Assign)
                 and any(isinstance(target, ast.Name) and target.id == "bl_info" for target in node.targets)), None)
    if not isinstance(info, dict) or info.get("name") != bl_info["name"]:
        raise ValueError("下载文件无法识别为 UV Effects 插件")
    version = info.get("version")
    if not isinstance(version, tuple) or len(version) != 3 or any(type(part) is not int or part < 0 for part in version):
        raise ValueError("下载文件的版本号无效")
    if tuple(info.get("blender", ())) > bpy.app.version:
        raise ValueError("此更新需要更高版本的 Blender")
    return version


def replace_uvfx_script(path, source):
    import os
    from importlib.util import cache_from_source
    from pathlib import Path
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, prefix=".uvfx-", suffix=".tmp", delete=False) as stream:
        staging = Path(stream.name)
        try:
            stream.write(source)
        except OSError:
            stream.close()
            staging.unlink(missing_ok=True)
            raise
    try:
        Path(cache_from_source(str(path))).unlink(missing_ok=True)
        os.replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)


def install_uvfx_update(source, version):
    import addon_utils
    import sys
    from pathlib import Path

    name = __name__
    path = Path(__file__).resolve()
    previous = path.read_bytes()
    if uvfx_update_version(previous) != bl_info["version"]:
        raise RuntimeError("本地脚本已变更，请先重新加载插件")
    errors = []
    addon_utils.disable(name, handle_error=errors.append)
    if errors:
        raise RuntimeError("旧版插件卸载失败，请重启 Blender 后重试")

    def load():
        sys.modules.pop(name, None)
        return addon_utils.enable(name, handle_error=errors.append)

    try:
        replace_uvfx_script(path, source)
        loaded = load()
        if loaded is None or Path(loaded.__file__).resolve() != path or loaded.bl_info["version"] != version:
            raise RuntimeError("新版插件加载失败")
    except Exception:
        if addon_utils.check(name)[1]:
            addon_utils.disable(name, handle_error=errors.append)
        replace_uvfx_script(path, previous)
        restored = load()
        if restored is None:
            raise RuntimeError("旧脚本已恢复，请重启 Blender 加载") from None
        raise RuntimeError("更新失败，已恢复并重载旧版插件") from None


def uvfx_update_popup(message, icon="INFO"):
    def draw(menu, context):
        menu.layout.label(text=message)

    bpy.context.window_manager.popup_menu(draw, title="UV Effects", icon=icon)


def finish_uvfx_update():
    from queue import Empty

    global _update_job
    if _update_job is None:
        return None
    try:
        source, error = _update_job.get_nowait()
    except Empty:
        return 0.2
    wm = bpy.context.window_manager
    blocked = uvfx_update_block_message()
    if blocked:
        _update_job = None
        uvfx_update_popup(blocked, "INFO")
        if wm is not None:
            for window in wm.windows:
                for area in window.screen.areas:
                    if area.type == "VIEW_3D":
                        area.tag_redraw()
        return None

    _update_job = None
    try:
        if error:
            raise error
        version = uvfx_update_version(source)
        remote = ".".join(map(str, version))
        if version <= bl_info["version"]:
            current = ".".join(map(str, bl_info["version"]))
            uvfx_update_popup(f"本地 {current} · GitHub {remote}，无需更新")
        else:
            install_uvfx_update(source, version)
            uvfx_update_popup(f"已更新并重载 {remote}", "CHECKMARK")
    except (OSError, RuntimeError, SyntaxError, ValueError) as exc:
        uvfx_update_popup(f"更新失败：{exc}", "ERROR")
    for window in wm.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
    return None


class OBJECT_OT_uvfx_update(bpy.types.Operator):
    bl_idname = "object.uvfx_update"
    bl_label = "检查更新"
    bl_description = "从 GitHub 下载比本地新的插件版本，并重新加载 UV Effects（请先结束特效预览）"

    def execute(self, context):
        import addon_utils
        from queue import Queue
        from threading import Thread

        global _update_job
        if _update_job is not None:
            return {"CANCELLED"}
        if not addon_utils.check(__name__)[1]:
            self.report({"WARNING"}, "请先在 Blender 插件设置中启用 UV Effects")
            return {"CANCELLED"}
        blocked = uvfx_update_block_message()
        if blocked:
            self.report({"WARNING"}, blocked)
            uvfx_update_popup(blocked, "INFO")
            return {"CANCELLED"}
        queue = Queue()

        def download():
            try:
                queue.put((download_uvfx_update(), None))
            except Exception as exc:
                queue.put((None, exc))

        _update_job = queue
        Thread(target=download, daemon=True, name="UVFX update download").start()
        bpy.app.timers.register(finish_uvfx_update, first_interval=0.2)
        return {"FINISHED"}


CLASSES = (OBJECT_OT_uvfx_arc_edit, OBJECT_OT_uvfx_update, UVFX_PG_slash_preview, OBJECT_OT_uvfx_slash_finish, OBJECT_OT_uvfx_lightning_next,
           OBJECT_OT_uvfx_gather_reset,
           OBJECT_OT_uv_effects_add, OBJECT_OT_uv_effects_demo, OBJECT_OT_uv_effects_axis, OBJECT_OT_uv_effects_reset,
           OBJECT_OT_uv_effects_texture, OBJECT_OT_uv_effects_rotate, OBJECT_OT_uvfx_mesh, OBJECT_OT_uvfx_slash,
           OBJECT_OT_uvfx_face_uv, OBJECT_OT_uvfx_restore_face_uv,
           VIEW3D_PT_uvfx_mesh, VIEW3D_PT_uv_effects, VIEW3D_PT_uvfx_common_uv,
           VIEW3D_PT_uvfx_layout, VIEW3D_PT_uvfx_face_uv, VIEW3D_PT_uvfx_vertex_color)


_uvfx_transform_keys = []


def register():
    global _preview_handle, _seam_handle, _arc_handle
    bpy.types.WindowManager.uvfx_vertex_alpha = bpy.props.BoolProperty(
        name="顶点 Alpha 预览", update=update_texture_transform
    )
    bpy.types.WindowManager.uvfx_selected_alpha = bpy.props.FloatProperty(
        name="所选顶点 Alpha", default=1.0, min=0.0, max=1.0, update=update_vertex_alpha
    )
    bpy.types.WindowManager.uvfx_seams = bpy.props.BoolProperty(name="UV Seam Overlay")
    bpy.types.WindowManager.uvfx_transparency = bpy.props.EnumProperty(
        name="透明预览",
        items=(
            ("OPAQUE", "不透明", "Show the texture without a transparency mask"),
            ("ALPHA", "贴图 Alpha", "Use the image alpha channel as opacity"),
            ("LUMA", "亮度去黑", "Use the original texture brightness as opacity"),
        ),
        default="OPAQUE", update=update_texture_transform,
    )
    bpy.types.WindowManager.uvfx_color_remap = bpy.props.BoolProperty(
        name="颜色映射", update=update_texture_transform
    )
    for name, label, default, callback in (
        ("color_dark", "暗部颜色", (0.0, 0.0, 0.0), update_texture_transform),
        ("color_light", "亮部颜色", (1.0, 1.0, 1.0), update_texture_transform),
        ("glow_color", "辉光颜色", (1.0, 1.0, 1.0), update_glow),
    ):
        setattr(bpy.types.WindowManager, f"uvfx_{name}", bpy.props.FloatVectorProperty(
            name=label, subtype="COLOR", size=3, min=0.0, max=1.0, default=default, update=callback
        ))
    bpy.types.WindowManager.uvfx_glow = bpy.props.BoolProperty(name="辉光", update=update_glow)
    bpy.types.WindowManager.uvfx_glow_threshold = bpy.props.FloatProperty(
        name="阈值", default=1.0, min=0.0, update=update_glow
    )
    bpy.types.WindowManager.uvfx_glow_strength = bpy.props.FloatProperty(
        name="扩散强度", default=1.0, min=0.0, update=update_glow
    )
    bpy.types.WindowManager.uvfx_height_tiling = bpy.props.FloatVectorProperty(
        name="Height Tiling", size=2, default=(1.0, 1.0), update=update_displacement
    )
    bpy.types.WindowManager.uvfx_flow_tiling = bpy.props.FloatVectorProperty(
        name="Flow Tiling", size=2, default=(1.0, 1.0), update=update_texture_transform
    )

    bpy.types.WindowManager.uvfx_displace = bpy.props.BoolProperty(name="顶点置换", update=update_displacement)
    bpy.types.WindowManager.uvfx_height = bpy.props.PointerProperty(type=bpy.types.Image, update=update_displacement)
    bpy.types.WindowManager.uvfx_vertex_source = bpy.props.BoolProperty(name="读取原始 UV", update=update_displacement)
    bpy.types.WindowManager.uvfx_height_strength = bpy.props.FloatProperty(name="置换强度", default=0.1, update=update_displacement)
    bpy.types.WindowManager.uvfx_direction = bpy.props.EnumProperty(
        name="方向", items=tuple((axis, axis, "") for axis in ("NORMAL", "X", "Y", "Z")),
        default="NORMAL", update=update_displacement,
    )
    bpy.types.WindowManager.uvfx_distort = bpy.props.BoolProperty(name="纹理扭曲", update=update_texture_transform)
    bpy.types.WindowManager.uvfx_flow = bpy.props.PointerProperty(type=bpy.types.Image, update=update_texture_transform)
    bpy.types.WindowManager.uvfx_flow_strength = bpy.props.FloatProperty(name="扭曲强度", default=0.1, update=update_texture_transform)
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.uvfx_slash_preview = bpy.props.PointerProperty(type=UVFX_PG_slash_preview)
    bpy.app.handlers.undo_pre.append(slash_before_undo)
    bpy.app.handlers.undo_post.append(native_history_changed)
    bpy.app.handlers.redo_post.append(native_history_changed)
    bpy.app.handlers.load_pre.append(forget_native_history)
    bpy.app.handlers.load_pre.append(clear_slash_session)
    keyconfig = bpy.context.window_manager.keyconfigs.addon
    if keyconfig:
        keymap = keyconfig.keymaps.new(name="Mesh", space_type="EMPTY")
        for key, operation in (("G", "MOVE"), ("R", "ROTATE"), ("S", "GROUP_SCALE")):
            item = keymap.keymap_items.new(OBJECT_OT_uvfx_face_uv.bl_idname, key, "PRESS",
                                           shift=True, alt=True)
            item.properties.operation = operation
            item.properties.interactive = True
            _uvfx_transform_keys.append((keymap, item))
    bpy.types.WindowManager.uv_effects_image = bpy.props.PointerProperty(
        type=bpy.types.Image, update=update_preview_image
    )
    bpy.types.WindowManager.uv_effects_tiling = bpy.props.FloatVectorProperty(
        name="Tiling", size=2, default=(1.0, 1.0), update=update_texture_transform
    )
    bpy.types.WindowManager.uv_effects_offset = bpy.props.FloatVectorProperty(
        name="Offset", size=2, default=(0.0, 0.0), update=update_texture_transform
    )
    bpy.types.WindowManager.uv_effects_rotation = bpy.props.FloatProperty(
        name="UV Rotation", subtype="ANGLE", update=update_texture_transform
    )
    bpy.types.WindowManager.uv_effects_wrap = bpy.props.EnumProperty(
        name="Texture Wrap",
        items=(
            ("REPEAT", "Repeat", "Repeat the texture outside the UV tile"),
            ("EXTEND", "Clamp", "Extend the edge pixels outside the UV tile"),
            ("MIRROR", "Mirror", "Repeat with alternating mirrored tiles"),
        ),
        default="REPEAT", update=update_texture_transform,
    )
    bpy.types.WindowManager.uv_effects_uv_texture = bpy.props.BoolProperty(
        name="Compare Texture", default=False, options={"SKIP_SAVE"}
    )
    bpy.types.WindowManager.uv_effects_preview = bpy.props.BoolProperty(
        name="UV Comparison", default=True, options={"SKIP_SAVE"}
    )
    if not bpy.app.background:
        _preview_handle = bpy.types.SpaceView3D.draw_handler_add(draw_uv_preview, (), "WINDOW", "POST_PIXEL")
        _arc_handle = bpy.types.SpaceView3D.draw_handler_add(draw_arc_highlight, (), "WINDOW", "POST_PIXEL")
        _seam_handle = bpy.types.SpaceView3D.draw_handler_add(draw_uv_seams, (), "WINDOW", "POST_VIEW")
        bpy.app.timers.register(refresh_live_curves, persistent=True)


def unregister():
    global _preview_handle, _seam_handle, _arc_handle, _update_job
    if _update_job is not None:
        if bpy.app.timers.is_registered(finish_uvfx_update):
            bpy.app.timers.unregister(finish_uvfx_update)
        _update_job = None
    bpy.app.handlers.load_pre.remove(clear_slash_session)
    bpy.app.handlers.undo_pre.remove(slash_before_undo)
    bpy.app.handlers.undo_post.remove(native_history_changed)
    bpy.app.handlers.redo_post.remove(native_history_changed)
    bpy.app.handlers.load_pre.remove(forget_native_history)
    forget_native_history()
    clear_slash_session()
    del bpy.types.WindowManager.uvfx_slash_preview
    for keymap, item in _uvfx_transform_keys:
        keymap.keymap_items.remove(item)
    _uvfx_transform_keys.clear()
    if _arc_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_arc_handle, "WINDOW")
        _arc_handle = None
    if _seam_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_seam_handle, "WINDOW")
        _seam_handle = None
    del bpy.types.WindowManager.uvfx_seams
    restore_glow_viewports()
    for scene in bpy.data.scenes:
        if hasattr(scene, "compositing_node_group"):
            tree = scene.compositing_node_group
            if tree and tree.get("uvfx_glow_preview"):
                scene.compositing_node_group = None
                if tree.users == 0:
                    bpy.data.node_groups.remove(tree)
        else:
            tree = scene.node_tree
            if tree and tree.get("uvfx_glow_preview"):
                remove_legacy_glow_preview(scene, tree)
    _glow_preview_links.clear()
    if bpy.app.timers.is_registered(refresh_live_curves):
        bpy.app.timers.unregister(refresh_live_curves)
    _curve_states.clear()
    if _preview_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_preview_handle, "WINDOW")
        _preview_handle = None
    del bpy.types.WindowManager.uv_effects_preview
    del bpy.types.WindowManager.uv_effects_image
    del bpy.types.WindowManager.uv_effects_tiling
    del bpy.types.WindowManager.uv_effects_offset
    del bpy.types.WindowManager.uv_effects_rotation
    del bpy.types.WindowManager.uv_effects_wrap
    for name in ("displace", "height", "vertex_source", "height_strength",
                 "direction", "distort", "flow", "flow_strength", "height_tiling", "flow_tiling",
                 "glow", "glow_threshold", "glow_strength",
                 "color_remap", "color_dark", "color_light", "glow_color", "transparency",
                 "vertex_alpha", "selected_alpha"):
        delattr(bpy.types.WindowManager, f"uvfx_{name}")
    del bpy.types.WindowManager.uv_effects_uv_texture
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
