# -*- coding: utf-8 -*-

import logging

from lxml import etree

_logger = logging.getLogger(__name__)


VIEW_NAME_PREFIX = "planning_slot_task."
ACTION_NAME = "Planning Analysis by Task"
MENU_NAME = "Planning Analysis by Task"
SUPPORTED_MODELS = ["planning.slot", "planning.slot.template", "planning.recurrency"]
PROJECT_STAGE_DOMAIN = "[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]"
TASK_PROJECT_STAGE_DOMAIN = "[('project_id', '=', project_id), ('project_id.stage_id', 'in', [1, 12, 7, 8, 10, 11]), ('is_closed', '=', False)]"


def post_init_hook(env):
    """Inject task_id into Planning views and create a task-based report.

    Odoo Enterprise Planning view external IDs can differ between editions and minor
    versions. To avoid hard dependency on a single XML ID, this hook scans existing
    Planning views and creates safe inherited views only where the target anchor exists.
    """
    _cleanup_broken_project_move_views(env)
    _cleanup_dynamic_records(env)
    _create_dynamic_views(env)
    _create_task_report(env)


def uninstall_hook(env):
    _cleanup_dynamic_records(env)


def _cleanup_broken_project_move_views(env):
    """Disable stale Studio views created while duplicate Project fields existed.

    Earlier versions could temporarily create multiple visible project_id fields on
    the Planning modal. If a user moved fields with Studio during that state, Studio
    may have generated an indexed XPath such as project_id[3]. After the duplicate
    field is removed, that XPath breaks the entire Planning view. We disable only
    those narrow stale move views; no business data is deleted.
    """
    View = env["ir.ui.view"].sudo()
    candidates = View.search([
        ("model", "in", SUPPORTED_MODELS),
        ("active", "=", True),
        ("arch_db", "ilike", "project_id"),
        ("arch_db", "ilike", "position=\"move\""),
    ])
    stale_views = View.browse()
    for view in candidates:
        arch = view.arch_db or ""
        if any(token in arch for token in (
            "field[@name='project_id'][2]",
            'field[@name="project_id"][2]',
            "field[@name='project_id'][3]",
            'field[@name="project_id"][3]',
            "field[@name='project_id'][4]",
            'field[@name="project_id"][4]',
            "field[@name='project_id'][5]",
            'field[@name="project_id"][5]',
        )):
            stale_views |= view
    if stale_views:
        _logger.warning(
            "Planning Task Selection: deactivating stale Studio Planning views with indexed project_id move xpaths: %s",
            ", ".join(stale_views.mapped("name")),
        )
        stale_views.write({"active": False})


def _cleanup_dynamic_records(env):
    View = env["ir.ui.view"].sudo()
    Action = env["ir.actions.act_window"].sudo()
    Menu = env["ir.ui.menu"].sudo()

    menus = Menu.search([("name", "=", MENU_NAME)])
    if menus:
        menus.unlink()

    actions = Action.search([("name", "=", ACTION_NAME), ("res_model", "=", "planning.slot")])
    if actions:
        actions.unlink()

    old_views = View.search([("name", "=like", VIEW_NAME_PREFIX + "%")])
    if old_views:
        old_views.unlink()


def _create_dynamic_views(env):
    View = env["ir.ui.view"].sudo()
    available_models = set(env.registry.models.keys())
    models_to_scan = [model for model in SUPPORTED_MODELS if model in available_models]

    all_views = View.search([
        ("model", "in", models_to_scan),
        ("type", "in", ["form", "tree", "list", "search", "gantt", "calendar", "pivot", "graph", "kanban"]),
        ("name", "not like", VIEW_NAME_PREFIX),
    ])

    # Some Odoo Enterprise Planning fields, especially Project on the shift modal,
    # are added by another inherited view. If we only inspect the primary/base view,
    # we may not see project_id and may add a second visible Project field.
    # Therefore: for form views, first detect whether any view layer already adds
    # project_id and inject Task after that real Project anchor.
    form_project_anchor_models = set()
    for view in all_views.filtered(lambda v: v.type == "form"):
        arch = view.arch_db or ""
        try:
            arch_root = etree.fromstring(arch.encode("utf-8"))
        except Exception:
            continue
        if _has_field(arch_root, "project_id"):
            form_project_anchor_models.add(view.model)

    processed_form_anchor = set()
    for view in all_views:
        # For non-form views, prefer base views to avoid injecting the same field into many inherited layers.
        if view.type != "form" and not _is_primary_or_base_view(view):
            continue

        arch = view.arch_db or ""
        try:
            arch_root = etree.fromstring(arch.encode("utf-8"))
        except Exception:
            continue

        # If Project is supplied by an inherited form view, extend only the first such
        # Project-bearing form layer. Do not touch the primary form fallback, otherwise
        # the modal shows two Project fields.
        if view.type == "form" and view.model in form_project_anchor_models:
            if not _has_field(arch_root, "project_id"):
                continue
            form_key = (view.model, view.type)
            if form_key in processed_form_anchor:
                continue
            processed_form_anchor.add(form_key)

        arch_inherit = _build_inherited_arch(
            view.type,
            arch,
            arch_root,
            view.model,
            form_has_project_anchor=(view.model in form_project_anchor_models),
        )
        if not arch_inherit:
            continue

        try:
            View.create({
                "name": "%s%s_%s_%s" % (VIEW_NAME_PREFIX, view.model.replace(".", "_"), view.type, view.id),
                "type": view.type,
                "model": view.model,
                "inherit_id": view.id,
                "arch_db": arch_inherit,
                "priority": 99,
            })
        except Exception as exc:  # Do not block module installation if one optional view differs.
            _logger.info("Planning Task Selection: could not extend view %s (%s): %s", view.name, view.id, exc)


def _create_task_report(env):
    """Create a dedicated planning.slot pivot/graph report grouped by Task."""
    if "planning.slot" not in env.registry.models:
        return

    View = env["ir.ui.view"].sudo()
    Action = env["ir.actions.act_window"].sudo()
    Menu = env["ir.ui.menu"].sudo()
    fields_map = env["planning.slot"]._fields

    measure = _first_existing_field(fields_map, [
        "allocated_hours",
        "allocated_percentage",
        "duration",
        "working_hours_count",
    ])

    pivot_fields = ["task_id", "project_id", "role_id", "resource_id", "employee_id", "company_id"]
    pivot_lines = []
    for field_name in pivot_fields:
        if field_name in fields_map:
            pivot_lines.append('        <field name="%s" type="row"/>' % field_name)
    if measure:
        pivot_lines.append('        <field name="%s" type="measure"/>' % measure)

    graph_lines = []
    if "task_id" in fields_map:
        graph_lines.append('        <field name="task_id"/>')
    if measure:
        graph_lines.append('        <field name="%s" type="measure"/>' % measure)

    pivot_view = False
    graph_view = False
    try:
        pivot_view = View.create({
            "name": VIEW_NAME_PREFIX + "planning_slot_task_report_pivot",
            "type": "pivot",
            "model": "planning.slot",
            "arch_db": """
<pivot string="Planning Analysis by Task">
%s
</pivot>
""" % "\n".join(pivot_lines),
            "priority": 98,
        })
    except Exception as exc:
        _logger.info("Planning Task Selection: could not create pivot report view: %s", exc)

    try:
        graph_view = View.create({
            "name": VIEW_NAME_PREFIX + "planning_slot_task_report_graph",
            "type": "graph",
            "model": "planning.slot",
            "arch_db": """
<graph string="Planning Analysis by Task" type="bar">
%s
</graph>
""" % "\n".join(graph_lines),
            "priority": 98,
        })
    except Exception as exc:
        _logger.info("Planning Task Selection: could not create graph report view: %s", exc)

    action_vals = {
        "name": ACTION_NAME,
        "res_model": "planning.slot",
        "view_mode": "pivot,graph",
        "context": "{'search_default_group_by_task_id': 1}",
        "domain": "[]",
    }
    try:
        action = Action.create(action_vals)
        view_sequence = 1
        if pivot_view:
            env["ir.actions.act_window.view"].sudo().create({
                "sequence": view_sequence,
                "view_mode": "pivot",
                "view_id": pivot_view.id,
                "act_window_id": action.id,
            })
            view_sequence += 1
        if graph_view:
            env["ir.actions.act_window.view"].sudo().create({
                "sequence": view_sequence,
                "view_mode": "graph",
                "view_id": graph_view.id,
                "act_window_id": action.id,
            })
    except Exception as exc:
        _logger.info("Planning Task Selection: could not create report action: %s", exc)
        return

    parent_menu = _find_planning_reporting_menu(env)
    if parent_menu:
        try:
            Menu.create({
                "name": MENU_NAME,
                "parent_id": parent_menu.id,
                "action": "ir.actions.act_window,%s" % action.id,
                "sequence": 99,
            })
        except Exception as exc:
            _logger.info("Planning Task Selection: could not create report menu: %s", exc)


def _find_planning_reporting_menu(env):
    Menu = env["ir.ui.menu"].sudo()
    planning_root = (
        env.ref("planning.planning_menu_root", raise_if_not_found=False)
        or env.ref("planning.menu_planning", raise_if_not_found=False)
    )
    if planning_root:
        reporting_menu = Menu.search([
            ("id", "child_of", planning_root.id),
            ("name", "=", "Reporting"),
        ], limit=1)
        if reporting_menu:
            return reporting_menu
        return planning_root

    reporting_menu = Menu.search([
        ("name", "=", "Reporting"),
        ("complete_name", "ilike", "Planning"),
    ], limit=1)
    if reporting_menu:
        return reporting_menu

    return Menu.search([("name", "=", "Planning")], limit=1)


def _first_existing_field(fields_map, candidates):
    for candidate in candidates:
        if candidate in fields_map:
            return candidate
    return False


def _is_primary_or_base_view(view):
    """Prefer base views to avoid injecting the same field into many inherited layers."""
    mode = getattr(view, "mode", False)
    if mode and mode != "primary":
        return False
    return not view.inherit_id or mode == "primary"


def _build_inherited_arch(view_type, arch, arch_root, model, form_has_project_anchor=False):
    if "task_id" not in _model_fields_safe(arch_root, model):
        return False
    if view_type == "form":
        return _form_arch(arch, arch_root, form_has_project_anchor=form_has_project_anchor)
    if view_type in ("tree", "list"):
        return _list_arch(arch, arch_root)
    if view_type == "search":
        return _search_arch(arch, arch_root)
    if view_type == "gantt":
        return _gantt_arch(arch, arch_root, model)
    if view_type == "calendar":
        return _calendar_arch(arch, arch_root)
    if view_type == "pivot":
        return _pivot_arch(arch, arch_root)
    if view_type == "graph":
        return _graph_arch(arch, arch_root)
    if view_type == "kanban":
        return _kanban_arch(arch, arch_root)
    return False


def _model_fields_safe(arch_root, model):
    # Placeholder to keep the function local and easy to adjust if extra model checks are needed.
    return {"task_id"}


def _has_field(arch_root, field_name):
    return bool(arch_root.xpath(".//field[@name='%s']" % field_name))


def _form_arch(arch, arch_root, form_has_project_anchor=False):
    if _has_field(arch_root, "task_id"):
        return False
    if _has_field(arch_root, "project_id"):
        return """
<data>
    <xpath expr="//field[@name='project_id']" position="attributes">
        <attribute name="domain">[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]</attribute>
    </xpath>
    <xpath expr="//field[@name='project_id'][1]" position="after">
        <field name="task_id" domain="[('project_id', '=', project_id), ('project_id.stage_id', 'in', [1, 12, 7, 8, 10, 11]), ('is_closed', '=', False)]" context="{'default_project_id': project_id}" options="{'no_create_edit': False}"/>
    </xpath>
</data>
"""

    # If another inherited form view already contains project_id, do not add a
    # fallback Project after role_id. The hook will extend that real Project anchor
    # instead. This prevents duplicate Project labels in the Planning modal.
    if form_has_project_anchor:
        return False

    if _has_field(arch_root, "role_id"):
        return """
<data>
    <xpath expr="//field[@name='role_id'][1]" position="after">
        <field name="project_id" domain="[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]"/>
        <field name="task_id" domain="[('project_id', '=', project_id), ('project_id.stage_id', 'in', [1, 12, 7, 8, 10, 11]), ('is_closed', '=', False)]" context="{'default_project_id': project_id}" options="{'no_create_edit': False}"/>
    </xpath>
</data>
"""
    if "<sheet" in arch:
        return """
<data>
    <xpath expr="//sheet[1]" position="inside">
        <group string="Project Task">
            <field name="project_id" domain="[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]"/>
            <field name="task_id" domain="[('project_id', '=', project_id), ('project_id.stage_id', 'in', [1, 12, 7, 8, 10, 11]), ('is_closed', '=', False)]" context="{'default_project_id': project_id}" options="{'no_create_edit': False}"/>
        </group>
    </xpath>
</data>
"""
    return False


def _list_arch(arch, arch_root):
    if _has_field(arch_root, "task_id"):
        return False
    if _has_field(arch_root, "project_id"):
        return """
<data>
    <xpath expr="//field[@name='project_id']" position="attributes">
        <attribute name="domain">[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]</attribute>
    </xpath>
    <xpath expr="//field[@name='project_id'][1]" position="after">
        <field name="task_id" optional="show"/>
    </xpath>
</data>
"""
    if _has_field(arch_root, "role_id"):
        return """
<data>
    <xpath expr="//field[@name='role_id'][1]" position="after">
        <field name="task_id" optional="show"/>
    </xpath>
</data>
"""
    root_tag = arch_root.tag
    if root_tag in ("tree", "list"):
        return """
<data>
    <xpath expr="/%s" position="inside">
        <field name="task_id" optional="show"/>
    </xpath>
</data>
""" % root_tag
    return False


def _search_arch(arch, arch_root):
    snippets = []
    if _has_field(arch_root, "project_id"):
        snippets.append("""
    <xpath expr="//field[@name='project_id']" position="attributes">
        <attribute name="domain">[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]</attribute>
    </xpath>
""")
    if not _has_field(arch_root, "task_id"):
        if _has_field(arch_root, "project_id"):
            snippets.append("""
    <xpath expr="//field[@name='project_id'][1]" position="after">
        <field name="task_id"/>
    </xpath>
""")
        else:
            snippets.append("""
    <xpath expr="//search[1]" position="inside">
        <field name="task_id"/>
    </xpath>
""")
    if "group_by_task_id" not in arch:
        snippets.append("""
    <xpath expr="//search[1]" position="inside">
        <separator/>
        <filter name="group_by_task_id" string="Task" context="{'group_by': 'task_id'}"/>
    </xpath>
""")
    if "filter_task_id_set" not in arch:
        snippets.append("""
    <xpath expr="//search[1]" position="inside">
        <filter name="filter_task_id_set" string="With Task" domain="[('task_id', '!=', False)]"/>
        <filter name="filter_task_id_not_set" string="Without Task" domain="[('task_id', '=', False)]"/>
    </xpath>
""")
    if not snippets:
        return False
    return "<data>\n%s\n</data>" % "\n".join(snippets)


def _gantt_arch(arch, arch_root, model):
    if not (arch_root.tag == "gantt" or "<gantt" in arch):
        return False

    snippets = []

    if not _has_field(arch_root, "task_id"):
        snippets.append("""
    <xpath expr="//gantt[1]" position="inside">
        <field name="task_id"/>
    </xpath>
""")

    if model == "planning.slot" and not _has_field(arch_root, "task_popup_info"):
        snippets.append("""
    <xpath expr="//gantt[1]" position="inside">
        <field name="task_popup_info"/>
    </xpath>
""")

    if model == "planning.slot" and not _has_field(arch_root, "task_popup_url"):
        snippets.append("""
    <xpath expr="//gantt[1]" position="inside">
        <field name="task_popup_url"/>
    </xpath>
""")

    # Planning Gantt popover content is defined inside //gantt/templates/div in Odoo Enterprise.
    # Add an explicit task line there so the popup shows both task ID and task name.
    has_popover_template = bool(arch_root.xpath(".//templates/div"))
    if model == "planning.slot" and has_popover_template and "planning-slot-task-popover" not in arch:
        snippets.append("""
    <xpath expr="//gantt/templates/div[1]" position="inside">
        <div t-if="task_popup_info" class="planning-slot-task-popover row no-gutters mt-1">
            <div class="col">
                <ul class="pl-1 mb-0">
                    <li>
                        <strong>Task: </strong>
                        <a t-att-href="task_popup_url" target="_self">
                            <t t-esc="task_popup_info"/>
                        </a>
                    </li>
                </ul>
            </div>
        </div>
    </xpath>
""")

    if not snippets:
        return False
    return "<data>\n%s\n</data>" % "\n".join(snippets)


def _calendar_arch(arch, arch_root):
    if _has_field(arch_root, "task_id"):
        return False
    if arch_root.tag == "calendar" or "<calendar" in arch:
        return """
<data>
    <xpath expr="//calendar[1]" position="inside">
        <field name="task_id"/>
    </xpath>
</data>
"""
    return False


def _pivot_arch(arch, arch_root):
    if _has_field(arch_root, "task_id"):
        return False
    if arch_root.tag == "pivot" or "<pivot" in arch:
        return """
<data>
    <xpath expr="//pivot[1]" position="inside">
        <field name="task_id" type="row"/>
    </xpath>
</data>
"""
    return False


def _graph_arch(arch, arch_root):
    if _has_field(arch_root, "task_id"):
        return False
    if arch_root.tag == "graph" or "<graph" in arch:
        return """
<data>
    <xpath expr="//graph[1]" position="inside">
        <field name="task_id"/>
    </xpath>
</data>
"""
    return False


def _kanban_arch(arch, arch_root):
    if _has_field(arch_root, "task_id"):
        return False
    if arch_root.tag == "kanban" or "<kanban" in arch:
        return """
<data>
    <xpath expr="//kanban[1]" position="inside">
        <field name="task_id"/>
    </xpath>
</data>
"""
    return False
