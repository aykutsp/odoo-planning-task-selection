# -*- coding: utf-8 -*-

from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


ALLOWED_PROJECT_STAGE_IDS = {1, 12, 7, 8, 10, 11}
PROJECT_STAGE_DOMAIN = "[(\'stage_id\', \'in\', [1, 12, 7, 8, 10, 11])]"
TASK_PROJECT_STAGE_DOMAIN = "[(\'project_id\', \'=\', project_id), (\'project_id.stage_id\', \'in\', [1, 12, 7, 8, 10, 11]), (\'is_closed\', \'=\', False)]"


class PlanningRecurrency(models.Model):
    _inherit = "planning.recurrency"

    project_id = fields.Many2one(
        domain=PROJECT_STAGE_DOMAIN,
        help="Only projects in the allowed planning stages can be selected.",
    )

    task_id = fields.Many2one(
        comodel_name="project.task",
        string="Task",
        index=True,
        domain=TASK_PROJECT_STAGE_DOMAIN,
        help="Project task related to this recurring planning shift.",
    )

    @api.onchange("project_id")
    def _onchange_project_id_task_id(self):
        for recurrency in self:
            if recurrency.task_id and recurrency.project_id and recurrency.task_id.project_id != recurrency.project_id:
                recurrency.task_id = False

    @api.onchange("task_id")
    def _onchange_task_id_project_id(self):
        for recurrency in self:
            if recurrency.task_id:
                recurrency.project_id = recurrency.task_id.project_id

    @api.constrains("project_id", "task_id")
    def _check_task_belongs_to_project(self):
        for recurrency in self:
            if recurrency.project_id and recurrency.project_id.stage_id.id not in ALLOWED_PROJECT_STAGE_IDS:
                raise ValidationError(_("The selected project is not in an allowed planning stage."))
            if recurrency.task_id and recurrency.project_id and recurrency.task_id.project_id != recurrency.project_id:
                raise ValidationError(_("The selected task must belong to the selected project."))
            if recurrency.task_id and recurrency.task_id.project_id.stage_id.id not in ALLOWED_PROJECT_STAGE_IDS:
                raise ValidationError(_("The selected task must belong to a project in an allowed planning stage."))
            if recurrency.task_id and recurrency.task_id.is_closed:
                raise ValidationError(_("Closed tasks cannot be selected in Planning."))
