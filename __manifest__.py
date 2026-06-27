# -*- coding: utf-8 -*-
{
    "name": "Planning Task Selection",
    "summary": "Select project tasks on Planning shifts and use them in Planning views/reports.",
    "description": """
Planning Task Selection
=======================
This module adds Project Task selection to Odoo Planning. Tasks are filtered by project and the field is injected into Planning forms, list views, search views, Gantt, calendar, pivot, graph, kanban and a dedicated task-based planning report when those views/menus are available.
    """,
    "version": "18.0.1.5.0",
    "category": "Services/Planning",
    "author": "Odoo Planning Task Selection Contributors",
    "website": "",
    "license": "LGPL-3",
    "depends": ["planning", "project"],
    "data": ["data/rebuild_dynamic_views.xml"],
    "installable": True,
    "application": False,
    "auto_install": False,
    "uninstall_hook": "uninstall_hook",
}
