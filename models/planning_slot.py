# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


ALLOWED_PROJECT_STAGE_IDS = {1, 12, 7, 8, 10, 11}
PROJECT_STAGE_DOMAIN = "[('stage_id', 'in', [1, 12, 7, 8, 10, 11])]"
TASK_PROJECT_STAGE_DOMAIN = "[('project_id', '=', project_id), ('project_id.stage_id', 'in', [1, 12, 7, 8, 10, 11]), ('is_closed', '=', False)]"


class PlanningSlot(models.Model):
    _inherit = "planning.slot"

    project_id = fields.Many2one(
        domain=PROJECT_STAGE_DOMAIN,
        help="Only projects in the allowed planning stages can be selected.",
    )

    task_id = fields.Many2one(
        comodel_name="project.task",
        string="Task",
        index=True,
        tracking=True,
        domain=TASK_PROJECT_STAGE_DOMAIN,
        help="Project task related to this planning shift. Only tasks from the selected project can be selected.",
    )

    task_popup_info = fields.Char(
        string="Task Info",
        compute="_compute_task_popup_info",
        help="Technical helper used to show the task name and ID in Planning Gantt popovers.",
    )

    task_popup_url = fields.Char(
        string="Task URL",
        compute="_compute_task_popup_info",
        help="Technical helper used to open the selected task from Planning Gantt popovers.",
    )

    @api.depends("task_id", "task_id.name")
    def _compute_task_popup_info(self):
        for slot in self:
            if slot.task_id:
                slot.task_popup_info = "[%s] %s" % (slot.task_id.id, slot.task_id.display_name)
                slot.task_popup_url = "/web#id=%s&model=project.task&view_type=form" % slot.task_id.id
            else:
                slot.task_popup_info = False
                slot.task_popup_url = False

    @api.onchange("project_id")
    def _onchange_project_id_task_id(self):
        """Keep the selected task consistent with the selected project."""
        for slot in self:
            if slot.task_id and slot.project_id and slot.task_id.project_id != slot.project_id:
                slot.task_id = False

    @api.onchange("task_id")
    def _onchange_task_id_project_id(self):
        """When a task is selected first, fill the corresponding project automatically."""
        for slot in self:
            if slot.task_id:
                slot.project_id = slot.task_id.project_id

    @api.constrains("project_id", "task_id")
    def _check_task_belongs_to_project(self):
        for slot in self:
            if slot.project_id and slot.project_id.stage_id.id not in ALLOWED_PROJECT_STAGE_IDS:
                raise ValidationError(_("The selected project is not in an allowed planning stage."))
            if slot.task_id and slot.project_id and slot.task_id.project_id != slot.project_id:
                raise ValidationError(_("The selected task must belong to the selected project."))
            if slot.task_id and slot.task_id.project_id.stage_id.id not in ALLOWED_PROJECT_STAGE_IDS:
                raise ValidationError(_("The selected task must belong to a project in an allowed planning stage."))
            if slot.task_id and slot.task_id.is_closed:
                raise ValidationError(_("Closed tasks cannot be selected in Planning."))

    def action_open_task(self):
        self.ensure_one()
        if not self.task_id:
            return False
        return {
            "type": "ir.actions.act_window",
            "name": _("Task"),
            "res_model": "project.task",
            "res_id": self.task_id.id,
            "view_mode": "form",
            "target": "current",
        }
