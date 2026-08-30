# -*- coding: utf-8 -*-

from odoo import models
from odoo.exceptions import UserError


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def action_open_xlsx_import_wizard(self):
        self.ensure_one()
        if self.state not in ('draft', 'sent'):
            raise UserError('Solo puede importar productos en cotizaciones o pedidos en borrador.')

        wizard = self.env['boson.sale.order.xlsx.import.wizard'].create({
            'order_id': self.id,
        })
        return {
            'type': 'ir.actions.act_window',
            'name': 'Importar productos desde Excel',
            'res_model': 'boson.sale.order.xlsx.import.wizard',
            'res_id': wizard.id,
            'view_mode': 'form',
            'target': 'new',
        }
