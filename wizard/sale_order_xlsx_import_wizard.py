# -*- coding: utf-8 -*-

import base64
import hashlib
import io
import re
import zipfile
from decimal import Decimal, InvalidOperation

from odoo import Command, fields, models
from odoo.exceptions import UserError

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None


MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_UNCOMPRESSED_SIZE = 50 * 1024 * 1024
MAX_ZIP_ENTRIES = 10000
MAX_DATA_ROWS = 5000
EXPECTED_HEADERS = ('SKU', 'CANTIDAD', 'PRECIO UNITARIO')


class SaleOrderXlsxImportWizard(models.TransientModel):
    _name = 'boson.sale.order.xlsx.import.wizard'
    _description = 'Importar productos a cotizacion desde Excel'

    order_id = fields.Many2one('sale.order', string='Cotizacion/Pedido', required=True, readonly=True)
    import_mode = fields.Selection(
        [('append', 'Agregar a las lineas actuales'), ('replace', 'Reemplazar lineas actuales')],
        string='Modo de importacion',
        default='append',
        required=True,
    )
    file_data = fields.Binary(string='Archivo XLSX', attachment=False)
    filename = fields.Char()
    state = fields.Selection([('upload', 'Cargar'), ('preview', 'Previsualizar')], default='upload')
    validated_file_hash = fields.Char(readonly=True)
    preview_line_ids = fields.One2many(
        'boson.sale.order.xlsx.import.preview',
        'wizard_id',
        string='Lineas detectadas',
    )
    preview_count = fields.Integer(string='Lineas a importar', readonly=True)
    template_file = fields.Binary(readonly=True, attachment=False)
    template_filename = fields.Char(readonly=True)

    def action_back(self):
        self.ensure_one()
        self.preview_line_ids.unlink()
        self.write({
            'state': 'upload',
            'validated_file_hash': False,
            'preview_count': 0,
        })
        return self._reopen()

    def action_download_template(self):
        self.ensure_one()
        if openpyxl is None:
            raise UserError('Falta instalar la libreria Python openpyxl.')

        workbook = openpyxl.Workbook()
        sheet = workbook.active
        sheet.title = 'Productos'
        sheet.append(EXPECTED_HEADERS)
        sheet.append(('000001', 1, 6.50))
        for cell in sheet[1]:
            cell.font = openpyxl.styles.Font(bold=True, color='000000')
            cell.fill = openpyxl.styles.PatternFill('solid', fgColor='FFE900')
        sheet.column_dimensions['A'].width = 18
        sheet.column_dimensions['B'].width = 14
        sheet.column_dimensions['C'].width = 18
        output = io.BytesIO()
        workbook.save(output)

        self.write({
            'template_file': base64.b64encode(output.getvalue()),
            'template_filename': 'plantilla_cotizacion_productos.xlsx',
        })
        return {
            'type': 'ir.actions.act_url',
            'url': (
                '/web/content/?model=%s&id=%s&field=template_file&filename_field=template_filename&download=true'
                % (self._name, self.id)
            ),
            'target': 'self',
        }

    def action_validate_file(self):
        self.ensure_one()
        self._check_order_is_editable()
        file_bytes = self._decode_file()
        rows = self._read_rows(file_bytes)
        preview_commands = self._build_preview_commands(rows)
        if not preview_commands:
            raise UserError('No se encontraron productos para importar.')

        self.preview_line_ids.unlink()
        self.write({
            'preview_line_ids': preview_commands,
            'preview_count': len(preview_commands),
            'validated_file_hash': hashlib.sha256(file_bytes).hexdigest(),
            'state': 'preview',
        })
        return self._reopen()

    def action_import(self):
        self.ensure_one()
        self._check_order_is_editable()
        if self.state != 'preview' or not self.preview_line_ids:
            raise UserError('Primero valide y previsualice el archivo.')
        file_bytes = self._decode_file()
        if hashlib.sha256(file_bytes).hexdigest() != self.validated_file_hash:
            raise UserError('El archivo cambio despues de la validacion. Vuelva a previsualizarlo.')

        order = self.order_id
        self._check_write_access(order)
        if self.import_mode == 'replace':
            order.order_line.unlink()

        line_commands = []
        for preview in self.preview_line_ids.sorted('id'):
            product = preview.product_id.with_context(lang=order.partner_id.lang)
            taxes = product.taxes_id.filtered(
                lambda tax: not tax.company_id or tax.company_id == order.company_id
            )
            if order.fiscal_position_id:
                taxes = order.fiscal_position_id.map_tax(taxes)
            line_commands.append(Command.create({
                'product_id': product.id,
                'name': product.get_product_multiline_description_sale(),
                'product_uom_qty': preview.quantity,
                'product_uom': product.uom_id.id,
                'price_unit': preview.price_unit,
                'tax_id': [Command.set(taxes.ids)],
            }))

        order.write({'order_line': line_commands})
        return {'type': 'ir.actions.act_window_close'}

    def _reopen(self):
        return {
            'type': 'ir.actions.act_window',
            'name': 'Importar productos desde Excel',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }

    def _check_order_is_editable(self):
        if self.order_id.state not in ('draft', 'sent'):
            raise UserError('Solo puede importar productos en cotizaciones o pedidos en borrador.')

    def _check_write_access(self, record):
        if hasattr(record, 'check_access'):
            record.check_access('write')
            return
        record.check_access_rights('write')
        record.check_access_rule('write')

    def _decode_file(self):
        if openpyxl is None:
            raise UserError('Falta instalar la libreria Python openpyxl.')
        if not self.file_data:
            raise UserError('Seleccione un archivo XLSX.')
        filename = (self.filename or '').lower()
        if filename and not filename.endswith('.xlsx'):
            raise UserError('El archivo debe tener extension .xlsx.')
        try:
            file_bytes = base64.b64decode(self.file_data)
        except Exception as exc:
            raise UserError('No se pudo leer el archivo adjunto.') from exc
        if len(file_bytes) > MAX_FILE_SIZE:
            raise UserError('El archivo supera el tamano maximo permitido de 5 MB.')
        self._validate_xlsx_archive(file_bytes)
        return file_bytes

    def _validate_xlsx_archive(self, file_bytes):
        try:
            with zipfile.ZipFile(io.BytesIO(file_bytes)) as archive:
                infos = archive.infolist()
                if len(infos) > MAX_ZIP_ENTRIES:
                    raise UserError('El archivo contiene demasiados elementos internos.')
                total_size = sum(info.file_size for info in infos)
                if total_size > MAX_UNCOMPRESSED_SIZE:
                    raise UserError('El archivo XLSX descomprimido supera el tamano permitido.')
        except zipfile.BadZipFile as exc:
            raise UserError('El archivo no es un XLSX valido.') from exc

    def _read_rows(self, file_bytes):
        try:
            workbook = openpyxl.load_workbook(io.BytesIO(file_bytes), read_only=True, data_only=False)
        except Exception as exc:
            raise UserError('No se pudo abrir el archivo XLSX.') from exc

        sheet = workbook.active
        header = [self._normalize_header(cell.value) for cell in next(sheet.iter_rows(min_row=1, max_row=1))]
        if tuple(header) != EXPECTED_HEADERS:
            raise UserError('El archivo debe contener exactamente las columnas: SKU, CANTIDAD y PRECIO UNITARIO.')

        rows = []
        for row_number, cells in enumerate(sheet.iter_rows(min_row=2, max_col=3), start=2):
            if row_number > MAX_DATA_ROWS + 1:
                raise UserError('El archivo supera el maximo de %s filas de datos.' % MAX_DATA_ROWS)
            values = [cell.value for cell in cells]
            if all(value in (None, '') for value in values):
                continue
            if any(cell.data_type == 'f' for cell in cells):
                raise UserError('No se permiten formulas en el archivo. Revise la fila %s.' % row_number)
            sku = self._normalize_sku(values[0])
            quantity = self._parse_decimal(values[1], 'cantidad', row_number)
            price_unit = self._parse_decimal(values[2], 'precio unitario', row_number)
            if not sku:
                raise UserError('La fila %s no tiene SKU.' % row_number)
            if quantity <= 0:
                raise UserError('La cantidad de la fila %s debe ser mayor a cero.' % row_number)
            if price_unit < 0:
                raise UserError('El precio unitario de la fila %s no puede ser negativo.' % row_number)
            rows.append((row_number, sku, float(quantity), float(price_unit)))
        return rows

    def _build_preview_commands(self, rows):
        Product = self.env['product.product']
        grouped = {}
        for row_number, sku, quantity, price_unit in rows:
            product = self._find_product(Product, sku)
            self._validate_product(product, sku, row_number)
            key = (product.id, price_unit)
            if key not in grouped:
                grouped[key] = {
                    'source_rows': [],
                    'sku': sku,
                    'product_id': product.id,
                    'quantity': 0.0,
                    'price_unit': price_unit,
                }
            grouped[key]['source_rows'].append(str(row_number))
            grouped[key]['quantity'] += quantity

        return [
            Command.create({
                'source_rows': ', '.join(data['source_rows']),
                'sku': data['sku'],
                'product_id': data['product_id'],
                'quantity': data['quantity'],
                'price_unit': data['price_unit'],
            })
            for data in grouped.values()
        ]

    def _find_product(self, Product, sku):
        candidates = self._sku_candidates(sku)
        domain = ['|', ('default_code', 'in', candidates), ('barcode', 'in', candidates)]
        products = Product.with_context(active_test=False).search(domain, limit=2)
        if len(products) > 1:
            raise UserError('El SKU %s coincide con mas de un producto.' % sku)
        return products

    def _validate_product(self, product, sku, row_number):
        if not product:
            raise UserError('No se encontro producto para el SKU %s en la fila %s.' % (sku, row_number))
        if not product.active:
            raise UserError('El producto %s esta archivado.' % product.display_name)
        company = product.company_id or product.product_tmpl_id.company_id
        if company and company != self.order_id.company_id:
            raise UserError('El producto %s pertenece a otra compania.' % product.display_name)

    def _sku_candidates(self, sku):
        candidates = [sku]
        digits = re.sub(r'\D', '', sku)
        if digits and digits == sku:
            candidates.extend(digits.zfill(size) for size in (6, 7, 8) if len(digits) <= size)
        return list(dict.fromkeys(candidates))

    def _normalize_header(self, value):
        return re.sub(r'\s+', ' ', str(value or '').strip().upper())

    def _normalize_sku(self, value):
        if value is None:
            return ''
        if isinstance(value, float) and value.is_integer():
            value = int(value)
        sku = str(value).strip()
        return sku.zfill(6) if sku.isdigit() and len(sku) < 6 else sku

    def _parse_decimal(self, value, label, row_number):
        if value is None or value == '':
            raise UserError('La fila %s no tiene %s.' % (row_number, label))
        if isinstance(value, str):
            value = value.strip().replace(' ', '')
            if ',' in value and '.' not in value:
                value = value.replace(',', '.')
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError) as exc:
            raise UserError('El valor de %s en la fila %s no es valido.' % (label, row_number)) from exc


class SaleOrderXlsxImportPreview(models.TransientModel):
    _name = 'boson.sale.order.xlsx.import.preview'
    _description = 'Vista previa de importacion de productos a cotizacion'

    wizard_id = fields.Many2one('boson.sale.order.xlsx.import.wizard', required=True, ondelete='cascade')
    source_rows = fields.Char(string='Filas')
    sku = fields.Char(string='SKU', readonly=True)
    product_id = fields.Many2one('product.product', string='Producto', readonly=True)
    quantity = fields.Float(string='Cantidad', readonly=True, digits='Product Unit of Measure')
    price_unit = fields.Float(string='Precio unitario', readonly=True, digits='Product Price')
