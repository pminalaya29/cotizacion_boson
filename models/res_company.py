# -*- coding: utf-8 -*-

from odoo import fields, models


class ResCompany(models.Model):
    _inherit = 'res.company'

    invoice_terms_note = fields.Text(
        string='Terminos y condiciones (cotizacion)',
        help='Texto de terminos y condiciones mostrado al pie de la cotizacion.',
    )
    invoice_payment_observation = fields.Text(
        string='Observacion de pago (cotizacion)',
        help='Texto adicional sobre condiciones de pago mostrado en la cotizacion.',
    )
    invoice_bank_law_note = fields.Char(
        string='Nota legal bancaria (cotizacion)',
        help='Nota legal breve mostrada junto a los datos bancarios de la cotizacion.',
    )
