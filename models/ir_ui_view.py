# -*- coding: utf-8 -*-

from odoo import api, models

from ..hooks.post_init_hook import (
    _cleanup_broken_project_move_views,
    _cleanup_dynamic_records,
    _create_dynamic_views,
    _create_task_report,
)


class IrUiView(models.Model):
    _inherit = "ir.ui.view"

    @api.model
    def _planning_slot_task_rebuild_dynamic_views(self):
        """Rebuild dynamic Planning Task views during install and module update."""
        _cleanup_broken_project_move_views(self.env)
        _cleanup_dynamic_records(self.env)
        _create_dynamic_views(self.env)
        _create_task_report(self.env)
        return True
