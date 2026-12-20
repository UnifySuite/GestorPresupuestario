"""
Transactions Views (PyQt6):
- CurrentMovementsView ("Movimientos Actuales")
- HistoryView ("Histórico")
"""
from datetime import date, timedelta
from typing import Callable

from PyQt6.QtCore import QDate, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor
from PyQt6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, CategoryTag, Transaction, User
from schemas.schemas import (
    CategoryTagCreate,
    TransactionClassify,
    TransactionCreate,
    TransactionUpdate,
    TransferCreate,
)
from services import account_service, category_service, transaction_service
from services.category_service import BUDGET_GROUP_LABELS
from services.transaction_service import get_tx_type_label


# ═══════════════════════════════════════════════════════════════════════════
# Reusable Category Multi-Select Dropdown Button (max 3 tags)
# ═══════════════════════════════════════════════════════════════════════════
class CategoryMultiSelectButton(QPushButton):
    selection_changed = pyqtSignal(list, str)

    def __init__(
        self,
        user_id: int,
        tags: list[CategoryTag],
        selected_ids: list[int] | None = None,
        on_tags_created: Callable | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user_id = user_id
        self.tags = list(tags)
        self.selected_ids: list[int] = list(selected_ids or [])[: settings.MAX_CATEGORIES_PER_TRANSACTION]
        self.on_tags_created = on_tags_created
        self._actions: dict[int, QAction] = {}
        self._menu = QMenu(self)
        self.setMenu(self._menu)
        self._rebuild_menu()
        self._refresh_label()

    def set_tags(self, tags: list[CategoryTag]):
        self.tags = list(tags)
        valid = {t.id for t in self.tags}
        self.selected_ids = [tid for tid in self.selected_ids if tid in valid][: settings.MAX_CATEGORIES_PER_TRANSACTION]
        self._rebuild_menu()
        self._refresh_label()

    def _rebuild_menu(self):
        self._menu.clear()
        self._actions.clear()

        for tag in self.tags:
            grp_lbl = BUDGET_GROUP_LABELS.get(tag.default_group, "")
            act = QAction(f"{tag.name} ({grp_lbl})", self._menu)
            act.setCheckable(True)
            act.setChecked(tag.id in self.selected_ids)
            act.triggered.connect(lambda checked, tid=tag.id: self._on_toggle(tid, checked))
            self._menu.addAction(act)
            self._actions[tag.id] = act

        self._menu.addSeparator()
        act_new = QAction("+ Nueva categoría...", self._menu)
        act_new.triggered.connect(self._create_new_tag)
        self._menu.addAction(act_new)

    def _on_toggle(self, tag_id: int, checked: bool):
        if checked:
            if tag_id not in self.selected_ids:
                if len(self.selected_ids) >= settings.MAX_CATEGORIES_PER_TRANSACTION:
                    self._actions[tag_id].setChecked(False)
                    QMessageBox.information(
                        self,
                        "Límite",
                        f"Máximo {settings.MAX_CATEGORIES_PER_TRANSACTION} categorías por movimiento.",
                    )
                    return
                self.selected_ids.append(tag_id)
        else:
            if tag_id in self.selected_ids:
                self.selected_ids.remove(tag_id)

        self._refresh_label()
        first_group = ""
        if self.selected_ids:
            tag_map = {t.id: t for t in self.tags}
            first_tag = tag_map.get(self.selected_ids[0])
            if first_tag:
                first_group = first_tag.default_group
        self.selection_changed.emit(list(self.selected_ids), first_group)

    def _create_new_tag(self):
        dlg = NewCategoryDialog(self.user_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.created_tag:
            new_tag = dlg.created_tag
            self.tags.append(new_tag)
            if len(self.selected_ids) < settings.MAX_CATEGORIES_PER_TRANSACTION:
                self.selected_ids.append(new_tag.id)
            self._rebuild_menu()
            self._refresh_label()
            self.selection_changed.emit(list(self.selected_ids), new_tag.default_group)
            if self.on_tags_created:
                self.on_tags_created()

    def _refresh_label(self):
        if not self.selected_ids:
            self.setText("Categorías (máx. 3)")
            return
        tag_map = {t.id: t for t in self.tags}
        names = [tag_map[tid].name for tid in self.selected_ids if tid in tag_map]
        joined = ", ".join(names)
        if len(joined) > 34:
            joined = joined[:31] + "..."
        self.setText(f"{joined} ({len(names)}/3)")

    def get_selected_ids(self) -> list[int]:
        return list(self.selected_ids)


# ═══════════════════════════════════════════════════════════════════════════
# Category Management Dialogs
# ═══════════════════════════════════════════════════════════════════════════
class NewCategoryDialog(QDialog):
    def __init__(self, user_id: int, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.created_tag: CategoryTag | None = None
        self.setWindowTitle("Nueva Categoría")
        self.resize(340, 220)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(20, 18, 20, 18)

        lay.addWidget(QLabel("Nombre:"))
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Ej. Mascotas, Gimnasio")
        lay.addWidget(self.txt_name)

        lay.addWidget(QLabel("Bloque por defecto:"))
        self.cb_group = QComboBox()
        for code in ("FIXED", "PERSONAL", "SAVINGS"):
            self.cb_group.addItem(BUDGET_GROUP_LABELS[code], code)
        self.cb_group.setCurrentIndex(1)
        lay.addWidget(self.cb_group)

        btns = QHBoxLayout()
        btn_c = QPushButton("Cancelar")
        btn_c.clicked.connect(self.reject)
        btn_ok = QPushButton("Crear")
        btn_ok.setObjectName("btn_primary")
        btn_ok.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(btn_c)
        btns.addWidget(btn_ok)
        lay.addLayout(btns)

    def _save(self):
        name = self.txt_name.text().strip()
        if not name:
            QMessageBox.warning(self, "Atención", "Ingresa un nombre.")
            return
        db = SessionLocal()
        try:
            tag = category_service.create_tag(
                db,
                self.user_id,
                CategoryTagCreate(
                    name=name,
                    default_group=self.cb_group.currentData(),
                    icon="",
                ),
            )
            db.expunge(tag)
            self.created_tag = tag
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
        finally:
            db.close()


class ManageCategoriesDialog(QDialog):
    def __init__(self, user_id: int, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.setWindowTitle("Categorías")
        self.resize(480, 420)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        hdr.addWidget(QLabel("<b>Categorías (máx. 3 por movimiento)</b>"))
        hdr.addStretch()
        btn_add = QPushButton("+ Nueva")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._add)
        hdr.addWidget(btn_add)
        lay.addLayout(hdr)

        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["Categoría", "Bloque", "Acción"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.table, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._refresh()

    def _refresh(self):
        db = SessionLocal()
        try:
            tags = category_service.ensure_default_tags(db, self.user_id)
            self.table.setRowCount(len(tags))
            for r, tag in enumerate(tags):
                self.table.setRowHeight(r, 38)
                self.table.setItem(r, 0, QTableWidgetItem(tag.name))
                self.table.setItem(r, 1, QTableWidgetItem(BUDGET_GROUP_LABELS.get(tag.default_group, tag.default_group)))
                btn_del = QPushButton("Eliminar")
                btn_del.setObjectName("btn_danger")
                btn_del.setStyleSheet("padding: 3px 8px; font-size: 11px;")
                tid = tag.id
                btn_del.clicked.connect(lambda _, x=tid: self._delete(x))
                self.table.setCellWidget(r, 2, btn_del)
        finally:
            db.close()

    def _add(self):
        dlg = NewCategoryDialog(self.user_id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._refresh()

    def _delete(self, tag_id: int):
        db = SessionLocal()
        try:
            category_service.delete_tag(db, self.user_id, tag_id)
        finally:
            db.close()
        self._refresh()


# ═══════════════════════════════════════════════════════════════════════════
# Internal Transfer Dialog
# ═══════════════════════════════════════════════════════════════════════════
class InternalTransferDialog(QDialog):
    def __init__(self, user: User, accounts: list[Account], parent=None):
        super().__init__(parent)
        self.user = user
        self.accounts = accounts
        self.setWindowTitle("Transferir entre tarjetas")
        self.resize(410, 360)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(22, 18, 22, 18)

        info = QLabel("No cuenta como ingreso ni gasto; solo ajusta el saldo entre tus tarjetas.")
        info.setWordWrap(True)
        info.setObjectName("subtitle")
        lay.addWidget(info)

        lay.addWidget(QLabel("Origen:"))
        self.cb_from = QComboBox()
        for a in accounts:
            self.cb_from.addItem(a.name, a.id)
        lay.addWidget(self.cb_from)

        lay.addWidget(QLabel("Destino:"))
        self.cb_to = QComboBox()
        for a in accounts:
            self.cb_to.addItem(a.name, a.id)
        if len(accounts) > 1:
            self.cb_to.setCurrentIndex(1)
        lay.addWidget(self.cb_to)

        lay.addWidget(QLabel("Monto:"))
        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setRange(1, 500_000_000)
        self.spn_amount.setDecimals(0)
        self.spn_amount.setSingleStep(5_000)
        self.spn_amount.setPrefix("$ ")
        lay.addWidget(self.spn_amount)

        lay.addWidget(QLabel("Descripción:"))
        self.txt_desc = QLineEdit("Transferencia interna")
        lay.addWidget(self.txt_desc)

        lay.addWidget(QLabel("Fecha:"))
        self.date_edit = QDateEdit()
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDate(QDate.currentDate())
        lay.addWidget(self.date_edit)

        btns = QHBoxLayout()
        btn_c = QPushButton("Cancelar")
        btn_c.clicked.connect(self.reject)
        btn_s = QPushButton("Guardar")
        btn_s.setObjectName("btn_primary")
        btn_s.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(btn_c)
        btns.addWidget(btn_s)
        lay.addLayout(btns)

    def _save(self):
        from_id = self.cb_from.currentData()
        to_id = self.cb_to.currentData()
        if from_id == to_id:
            QMessageBox.warning(self, "Atención", "Elige dos tarjetas distintas.")
            return
        if self.spn_amount.value() <= 0:
            QMessageBox.warning(self, "Atención", "Monto inválido.")
            return

        qd = self.date_edit.date()
        db = SessionLocal()
        try:
            transaction_service.create_transfer(
                db,
                self.user,
                TransferCreate(
                    from_account_id=from_id,
                    to_account_id=to_id,
                    amount=self.spn_amount.value(),
                    description=self.txt_desc.text().strip() or "Transferencia interna",
                    transaction_date=date(qd.year(), qd.month(), qd.day()),
                ),
            )
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
        finally:
            db.close()


# ═══════════════════════════════════════════════════════════════════════════
# Add / Edit Transaction Dialog
# ═══════════════════════════════════════════════════════════════════════════
class TransactionFormDialog(QDialog):
    def __init__(
        self,
        user: User,
        accounts: list[Account],
        tags: list[CategoryTag],
        default_type: str = "EXPENSE",
        tx: Transaction | None = None,
        allow_pending_option: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.tx = tx
        self.setWindowTitle("Editar Movimiento" if tx else "Nuevo Movimiento")
        self.resize(440, 490)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(22, 18, 22, 18)

        lay.addWidget(QLabel("Tipo:"))
        h_type = QHBoxLayout()
        self.type_group = QButtonGroup(self)
        self.btn_inc = QPushButton("Ingreso")
        self.btn_inc.setObjectName("type_income")
        self.btn_inc.setCheckable(True)
        self.btn_exp = QPushButton("Egreso")
        self.btn_exp.setObjectName("type_expense")
        self.btn_exp.setCheckable(True)
        self.btn_neu = QPushButton("Neutro")
        self.btn_neu.setObjectName("type_neutral")
        self.btn_neu.setCheckable(True)

        self.type_group.addButton(self.btn_inc)
        self.type_group.addButton(self.btn_exp)
        self.type_group.addButton(self.btn_neu)
        h_type.addWidget(self.btn_inc)
        h_type.addWidget(self.btn_exp)
        h_type.addWidget(self.btn_neu)
        lay.addLayout(h_type)

        init_type = tx.type if tx else default_type
        if init_type == "INCOME":
            self.btn_inc.setChecked(True)
        elif init_type == "NEUTRAL":
            self.btn_neu.setChecked(True)
        else:
            self.btn_exp.setChecked(True)

        if tx and tx.type == "TRANSFER":
            self.btn_inc.setEnabled(False)
            self.btn_exp.setEnabled(False)
            self.btn_neu.setEnabled(False)

        lay.addWidget(QLabel("Descripción:"))
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("Ej. Supermercado, Sueldo, Steam")
        if tx:
            self.txt_desc.setText(tx.description)
        lay.addWidget(self.txt_desc)

        h_amt = QHBoxLayout()
        v1 = QVBoxLayout()
        v1.addWidget(QLabel("Monto:"))
        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setRange(0, 500_000_000)
        self.spn_amount.setDecimals(0)
        self.spn_amount.setSingleStep(1_000)
        self.spn_amount.setPrefix("$ ")
        if tx:
            self.spn_amount.setValue(abs(tx.amount))
        v1.addWidget(self.spn_amount)

        v2 = QVBoxLayout()
        v2.addWidget(QLabel("Fecha:"))
        self.date_picker = QDateEdit()
        self.date_picker.setCalendarPopup(True)
        if tx and tx.transaction_date:
            d = tx.transaction_date
            self.date_picker.setDate(QDate(d.year, d.month, d.day))
        else:
            self.date_picker.setDate(QDate.currentDate())
        v2.addWidget(self.date_picker)
        h_amt.addLayout(v1)
        h_amt.addLayout(v2)
        lay.addLayout(h_amt)

        lay.addWidget(QLabel("Tarjeta:"))
        self.cb_acc = QComboBox()
        for a in accounts:
            self.cb_acc.addItem(a.name, a.id)
        if tx:
            idx = self.cb_acc.findData(tx.account_id)
            if idx >= 0:
                self.cb_acc.setCurrentIndex(idx)
        lay.addWidget(self.cb_acc)

        lay.addWidget(QLabel("Categorías (máx. 3):"))
        init_tag_ids = [t.id for t in tx.tags] if (tx and tx.tags) else []
        self.btn_tags = CategoryMultiSelectButton(user.id, tags, selected_ids=init_tag_ids, parent=self)
        self.btn_tags.selection_changed.connect(self._on_tags_changed)
        lay.addWidget(self.btn_tags)

        self.lbl_group = QLabel("Bloque:")
        lay.addWidget(self.lbl_group)
        self.cb_group = QComboBox()
        for code in ("FIXED", "PERSONAL", "SAVINGS"):
            self.cb_group.addItem(BUDGET_GROUP_LABELS[code], code)
        if tx and tx.category in ("FIXED", "PERSONAL", "SAVINGS"):
            g_idx = self.cb_group.findData(tx.category)
            if g_idx >= 0:
                self.cb_group.setCurrentIndex(g_idx)
        else:
            self.cb_group.setCurrentIndex(1)
        lay.addWidget(self.cb_group)

        self.btn_inc.toggled.connect(self._toggle_group_visibility)
        self.btn_exp.toggled.connect(self._toggle_group_visibility)
        self.btn_neu.toggled.connect(self._toggle_group_visibility)
        self._toggle_group_visibility()

        lay.addWidget(QLabel("Nota (opcional):"))
        self.txt_notes = QLineEdit()
        if tx and tx.notes:
            self.txt_notes.setText(tx.notes)
        lay.addWidget(self.txt_notes)

        self.chk_pending = QCheckBox("Dejar por clasificar")
        self.chk_pending.setVisible(allow_pending_option and tx is None)
        lay.addWidget(self.chk_pending)

        btns = QHBoxLayout()
        btn_c = QPushButton("Cancelar")
        btn_c.clicked.connect(self.reject)
        btn_s = QPushButton("Guardar")
        btn_s.setObjectName("btn_primary")
        btn_s.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(btn_c)
        btns.addWidget(btn_s)
        lay.addLayout(btns)

    def _toggle_group_visibility(self):
        is_exp = self.btn_exp.isChecked()
        self.lbl_group.setVisible(is_exp)
        self.cb_group.setVisible(is_exp)

    def _on_tags_changed(self, _ids: list[int], default_group: str):
        if default_group:
            idx = self.cb_group.findData(default_group)
            if idx >= 0:
                self.cb_group.setCurrentIndex(idx)

    def _selected_type(self) -> str:
        if self.tx and self.tx.type == "TRANSFER":
            return "TRANSFER"
        if self.btn_inc.isChecked():
            return "INCOME"
        if self.btn_neu.isChecked():
            return "NEUTRAL"
        return "EXPENSE"

    def _save(self):
        if not self.txt_desc.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa una descripción.")
            return
        if self.spn_amount.value() <= 0:
            QMessageBox.warning(self, "Atención", "El monto debe ser mayor a 0.")
            return
        self.accept()

    def get_data(self) -> dict:
        qd = self.date_picker.date()
        tx_type = self._selected_type()
        return {
            "account_id": self.cb_acc.currentData(),
            "type": tx_type,
            "amount": self.spn_amount.value(),
            "description": self.txt_desc.text().strip(),
            "transaction_date": date(qd.year(), qd.month(), qd.day()),
            "category": self.cb_group.currentData() if tx_type == "EXPENSE" else None,
            "tag_ids": self.btn_tags.get_selected_ids(),
            "notes": self.txt_notes.text().strip() or None,
            "status": "PENDING" if self.chk_pending.isChecked() else "CLASSIFIED",
        }


# ═══════════════════════════════════════════════════════════════════════════
# Card Row Widget for "Movimientos Actuales"
# ═══════════════════════════════════════════════════════════════════════════
class PendingMovementCard(QFrame):
    def __init__(
        self,
        user: User,
        tx: Transaction,
        accounts: list[Account],
        tags: list[CategoryTag],
        on_classified: Callable,
        on_deleted: Callable,
        on_tags_updated: Callable,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.tx = tx
        self.tx_id = tx.id
        self.accounts = accounts
        self._acc_map = {a.id: a for a in accounts}
        self.on_classified = on_classified
        self.on_deleted = on_deleted
        self.setObjectName("card")

        code = user.currency_code or "CLP"
        main_v = QVBoxLayout(self)
        main_v.setContentsMargins(16, 12, 16, 12)
        main_v.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)

        if tx.occurred_at:
            date_str = tx.occurred_at.strftime("%d/%m/%Y %H:%M")
        elif tx.transaction_date:
            date_str = tx.transaction_date.strftime("%d/%m/%Y")
        else:
            date_str = ""
        lbl_date = QLabel(date_str)
        lbl_date.setObjectName("pill_info")
        top.addWidget(lbl_date)

        self.lbl_hist_badge = QLabel("Solo historial")
        self.lbl_hist_badge.setStyleSheet(
            "background-color: rgba(148, 163, 184, 0.16); color: #cbd5e1; "
            "border: 1px solid rgba(148, 163, 184, 0.32); border-radius: 10px; "
            "padding: 3px 9px; font-size: 11px; font-weight: 600;"
        )
        self.lbl_hist_badge.setToolTip("Anterior a la fecha de corte de la tarjeta: no modifica el saldo actual.")
        top.addWidget(self.lbl_hist_badge)

        desc_box = QVBoxLayout()
        desc_box.setSpacing(2)
        lbl_desc = QLabel(f"<b>{tx.description}</b>")
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 14px; color: #ffffff;")
        desc_box.addWidget(lbl_desc)

        lbl_origin = QLabel(tx.source_email if tx.source_email else "Manual")
        lbl_origin.setObjectName("subtitle")
        desc_box.addWidget(lbl_origin)
        top.addLayout(desc_box, 1)

        lbl_amt = QLabel(format_money(abs(tx.amount), code))
        amt_col = "#4ade80" if tx.type == "INCOME" else "#f87171"
        lbl_amt.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {amt_col};")
        top.addWidget(lbl_amt)
        main_v.addLayout(top)

        ctrl = QHBoxLayout()
        ctrl.setSpacing(8)

        self.type_group = QButtonGroup(self)
        self.btn_inc = QPushButton("Ingreso")
        self.btn_inc.setObjectName("type_income")
        self.btn_inc.setCheckable(True)

        self.btn_exp = QPushButton("Egreso")
        self.btn_exp.setObjectName("type_expense")
        self.btn_exp.setCheckable(True)

        self.btn_neu = QPushButton("Neutro")
        self.btn_neu.setObjectName("type_neutral")
        self.btn_neu.setCheckable(True)

        self.type_group.addButton(self.btn_inc)
        self.type_group.addButton(self.btn_exp)
        self.type_group.addButton(self.btn_neu)

        if tx.type == "INCOME":
            self.btn_inc.setChecked(True)
        elif tx.type == "NEUTRAL":
            self.btn_neu.setChecked(True)
        else:
            self.btn_exp.setChecked(True)

        ctrl.addWidget(self.btn_inc)
        ctrl.addWidget(self.btn_exp)
        ctrl.addWidget(self.btn_neu)

        init_tag_ids = [t.id for t in tx.tags] if tx.tags else []
        self.btn_tags = CategoryMultiSelectButton(
            user.id, tags, selected_ids=init_tag_ids, on_tags_created=on_tags_updated, parent=self
        )
        self.btn_tags.selection_changed.connect(self._on_tags_changed)
        ctrl.addWidget(self.btn_tags)

        self.cb_group = QComboBox()
        for gcode in ("FIXED", "PERSONAL", "SAVINGS"):
            self.cb_group.addItem(BUDGET_GROUP_LABELS[gcode], gcode)
        if tx.category in ("FIXED", "PERSONAL", "SAVINGS"):
            g_idx = self.cb_group.findData(tx.category)
            if g_idx >= 0:
                self.cb_group.setCurrentIndex(g_idx)
        else:
            self.cb_group.setCurrentIndex(1)
        ctrl.addWidget(self.cb_group)

        self.cb_card = QComboBox()
        for acc in accounts:
            self.cb_card.addItem(acc.name, acc.id)
        c_idx = self.cb_card.findData(tx.account_id)
        if c_idx >= 0:
            self.cb_card.setCurrentIndex(c_idx)
        self.cb_card.currentIndexChanged.connect(self._update_hist_badge)
        ctrl.addWidget(self.cb_card)
        self._update_hist_badge()

        ctrl.addStretch()

        btn_save = QPushButton("Clasificar")
        btn_save.setObjectName("btn_success")
        btn_save.clicked.connect(self._handle_classify)
        ctrl.addWidget(btn_save)

        btn_del = QPushButton("Descartar")
        btn_del.setObjectName("btn_danger")
        btn_del.clicked.connect(self._handle_delete)
        ctrl.addWidget(btn_del)
        main_v.addLayout(ctrl)

        self.transfer_row = QFrame()
        self.transfer_row.setObjectName("inner_panel")
        tf_lay = QHBoxLayout(self.transfer_row)
        tf_lay.setContentsMargins(10, 6, 10, 6)
        tf_lay.setSpacing(8)

        self.chk_internal = QCheckBox("Transferencia entre mis tarjetas:")
        tf_lay.addWidget(self.chk_internal)

        self.cb_tf_dir = QComboBox()
        self.cb_tf_dir.addItem("Hacia →", "OUT")
        self.cb_tf_dir.addItem("Desde ←", "IN")
        self.cb_tf_dir.setEnabled(False)
        tf_lay.addWidget(self.cb_tf_dir)

        self.cb_tf_target = QComboBox()
        for acc in accounts:
            self.cb_tf_target.addItem(acc.name, acc.id)
        if len(accounts) > 1:
            for i, acc in enumerate(accounts):
                if acc.id != tx.account_id:
                    self.cb_tf_target.setCurrentIndex(i)
                    break
        self.cb_tf_target.setEnabled(False)
        tf_lay.addWidget(self.cb_tf_target)
        tf_lay.addStretch()

        self.chk_internal.toggled.connect(self.cb_tf_dir.setEnabled)
        self.chk_internal.toggled.connect(self.cb_tf_target.setEnabled)
        main_v.addWidget(self.transfer_row)

        self.btn_inc.toggled.connect(self._sync_controls)
        self.btn_exp.toggled.connect(self._sync_controls)
        self.btn_neu.toggled.connect(self._sync_controls)
        self._sync_controls()

    def _update_hist_badge(self):
        acc = self._acc_map.get(self.cb_card.currentData())
        is_hist = not account_service.affects_account_balance(self.tx, acc)
        self.lbl_hist_badge.setVisible(is_hist)

    def _sync_controls(self):
        is_exp = self.btn_exp.isChecked()
        is_neu = self.btn_neu.isChecked()
        self.cb_group.setVisible(is_exp)
        self.transfer_row.setVisible(is_neu and len(self.accounts) >= 2)
        if not is_neu:
            self.chk_internal.setChecked(False)

    def _on_tags_changed(self, _ids: list[int], default_group: str):
        if default_group:
            idx = self.cb_group.findData(default_group)
            if idx >= 0:
                self.cb_group.setCurrentIndex(idx)

    def _handle_classify(self):
        if self.btn_inc.isChecked():
            tx_type = "INCOME"
        elif self.btn_neu.isChecked():
            tx_type = "TRANSFER" if self.chk_internal.isChecked() else "NEUTRAL"
        else:
            tx_type = "EXPENSE"

        selected_card = self.cb_card.currentData()
        target_card = self.cb_tf_target.currentData() if tx_type == "TRANSFER" else None
        if tx_type == "TRANSFER" and target_card == selected_card:
            QMessageBox.warning(self, "Atención", "Elige una tarjeta distinta.")
            return

        payload = TransactionClassify(
            tx_type=tx_type,
            budget_group=self.cb_group.currentData() if tx_type == "EXPENSE" else None,
            tag_ids=self.btn_tags.get_selected_ids(),
            account_id=selected_card,
            target_account_id=target_card,
            transfer_direction=self.cb_tf_dir.currentData() or "OUT",
        )
        db = SessionLocal()
        try:
            transaction_service.classify_transaction(db, self.user, self.tx_id, payload)
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            return
        finally:
            db.close()
        self.on_classified()

    def _handle_delete(self):
        reply = QMessageBox.question(
            self,
            "Descartar",
            "¿Eliminar este movimiento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                transaction_service.delete_transaction(db, self.user, self.tx_id)
            finally:
                db.close()
            self.on_deleted()


# ═══════════════════════════════════════════════════════════════════════════
# View 1: Movimientos Actuales
# ═══════════════════════════════════════════════════════════════════════════
class CurrentMovementsView(QWidget):
    def __init__(self, user: User, on_data_changed: Callable | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.on_data_changed = on_data_changed

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_t = QVBoxLayout()
        lbl_head = QLabel("Movimientos Actuales")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Clasifica pendientes y asigna hasta 3 categorías.")
        lbl_sub.setObjectName("subtitle")
        v_t.addWidget(lbl_head)
        v_t.addWidget(lbl_sub)
        h_head.addLayout(v_t, 1)

        btn_cats = QPushButton("Categorías")
        btn_cats.clicked.connect(self._manage_categories)
        h_head.addWidget(btn_cats)

        btn_tf = QPushButton("Entre mis tarjetas")
        btn_tf.clicked.connect(self._handle_transfer)
        h_head.addWidget(btn_tf)

        btn_add = QPushButton("+ Registrar")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._handle_add)
        h_head.addWidget(btn_add)
        layout.addLayout(h_head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_container = QWidget()
        self.list_layout = QVBoxLayout(self.list_container)
        self.list_layout.setContentsMargins(0, 4, 4, 12)
        self.list_layout.setSpacing(10)
        scroll.setWidget(self.list_container)
        layout.addWidget(scroll, 1)

        self.refresh()

    def _clear_list(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def refresh(self):
        self._clear_list()
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            tags = category_service.ensure_default_tags(db, self.user.id)
            pending = transaction_service.get_pending_transactions(db, self.user.id)

            if not pending:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(30, 36, 30, 36)
                el.setAlignment(Qt.AlignmentFlag.AlignCenter)
                l_t = QLabel("Sin movimientos pendientes")
                l_t.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
                l_t.setAlignment(Qt.AlignmentFlag.AlignCenter)
                l_s = QLabel("Sincroniza tus correos o registra un movimiento.")
                l_s.setObjectName("subtitle")
                l_s.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(l_t)
                el.addWidget(l_s)
                self.list_layout.addWidget(empty)
            else:
                for tx in pending:
                    card = PendingMovementCard(
                        user=self.user,
                        tx=tx,
                        accounts=accounts,
                        tags=tags,
                        on_classified=self._after_change,
                        on_deleted=self._after_change,
                        on_tags_updated=self.refresh,
                    )
                    self.list_layout.addWidget(card)
            self.list_layout.addStretch()
        finally:
            db.close()

        if self.on_data_changed:
            self.on_data_changed()

    def _after_change(self):
        self.refresh()

    def _manage_categories(self):
        dlg = ManageCategoriesDialog(self.user.id, parent=self)
        dlg.exec()
        self.refresh()

    def _handle_add(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            tags = category_service.ensure_default_tags(db, self.user.id)
        finally:
            db.close()

        if not accounts:
            QMessageBox.warning(self, "Sin tarjetas", "Agrega una tarjeta primero.")
            return

        dlg = TransactionFormDialog(self.user, accounts, tags, allow_pending_option=True, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                transaction_service.ingest_transaction(db, self.user, TransactionCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            self.refresh()

    def _handle_transfer(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()

        if len(accounts) < 2:
            QMessageBox.information(self, "Atención", "Necesitas al menos 2 tarjetas.")
            return

        dlg = InternalTransferDialog(self.user, accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()


# ═══════════════════════════════════════════════════════════════════════════
# View 2: Histórico
# ═══════════════════════════════════════════════════════════════════════════
class HistoryView(QWidget):
    def __init__(self, user: User, on_data_changed: Callable | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.on_data_changed = on_data_changed

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_t = QVBoxLayout()
        lbl_head = QLabel("Histórico")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Ingresos, egresos y transferencias.")
        lbl_sub.setObjectName("subtitle")
        v_t.addWidget(lbl_head)
        v_t.addWidget(lbl_sub)
        h_head.addLayout(v_t)
        h_head.addStretch()

        btn_inc = QPushButton("+ Ingreso")
        btn_inc.setObjectName("btn_success")
        btn_inc.clicked.connect(lambda: self._handle_add("INCOME"))
        h_head.addWidget(btn_inc)

        btn_exp = QPushButton("+ Egreso")
        btn_exp.setObjectName("btn_danger")
        btn_exp.clicked.connect(lambda: self._handle_add("EXPENSE"))
        h_head.addWidget(btn_exp)

        btn_tf = QPushButton("Entre tarjetas")
        btn_tf.setObjectName("btn_primary")
        btn_tf.clicked.connect(self._handle_transfer)
        h_head.addWidget(btn_tf)
        layout.addLayout(h_head)

        filt_frame = QFrame()
        filt_frame.setObjectName("card")
        f_lay = QHBoxLayout(filt_frame)
        f_lay.setContentsMargins(12, 10, 12, 10)
        f_lay.setSpacing(8)

        self.cb_period = QComboBox()
        self.cb_period.addItem("Este mes", "THIS_MONTH")
        self.cb_period.addItem("30 días", "30D")
        self.cb_period.addItem("3 meses", "90D")
        self.cb_period.addItem("1 año", "365D")
        self.cb_period.addItem("Todo", "ALL")
        self.cb_period.setCurrentIndex(4)
        self.cb_period.currentIndexChanged.connect(self.refresh)
        f_lay.addWidget(self.cb_period)

        self.cb_type = QComboBox()
        self.cb_type.addItem("Todos los tipos", None)
        self.cb_type.addItem("Ingresos", "INCOME")
        self.cb_type.addItem("Egresos", "EXPENSE")
        self.cb_type.addItem("Entre tarjetas", "TRANSFER")
        self.cb_type.addItem("Neutros", "NEUTRAL")
        self.cb_type.currentIndexChanged.connect(self.refresh)
        f_lay.addWidget(self.cb_type)

        self.cb_card = QComboBox()
        self.cb_card.currentIndexChanged.connect(self.refresh)
        f_lay.addWidget(self.cb_card)

        self.cb_group = QComboBox()
        self.cb_group.addItem("Todos los bloques", None)
        self.cb_group.addItem("Gasto Fijo", "FIXED")
        self.cb_group.addItem("Gasto Personal", "PERSONAL")
        self.cb_group.addItem("Ahorro", "SAVINGS")
        self.cb_group.currentIndexChanged.connect(self.refresh)
        f_lay.addWidget(self.cb_group)

        self.cb_tag = QComboBox()
        self.cb_tag.currentIndexChanged.connect(self.refresh)
        f_lay.addWidget(self.cb_tag)

        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Buscar...")
        self.txt_search.textChanged.connect(self.refresh)
        f_lay.addWidget(self.txt_search, 1)

        layout.addWidget(filt_frame)

        self.h_totals = QHBoxLayout()
        self.h_totals.setSpacing(12)
        layout.addLayout(self.h_totals)

        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([
            "Fecha",
            "Descripción",
            "Tarjeta",
            "Tipo",
            "Categorías",
            "Bloque",
            "Monto",
            "Acciones",
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        self.refresh()

    def _clear_totals(self):
        while self.h_totals.count():
            item = self.h_totals.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_total_pill(self, label: str, val: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        vl = QVBoxLayout(f)
        vl.setContentsMargins(14, 10, 14, 10)
        l1 = QLabel(label)
        l1.setObjectName("metric_lbl")
        l2 = QLabel(val)
        l2.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {color};")
        vl.addWidget(l1)
        vl.addWidget(l2)
        return f

    def _populate_dynamic_filters(self, db):
        cur_card = self.cb_card.currentData()
        cur_tag = self.cb_tag.currentData()

        self.cb_card.blockSignals(True)
        self.cb_card.clear()
        self.cb_card.addItem("Todas las tarjetas", None)
        for acc in account_service.get_accounts(db, self.user.id):
            self.cb_card.addItem(acc.name, acc.id)
        if cur_card is not None:
            idx = self.cb_card.findData(cur_card)
            if idx >= 0:
                self.cb_card.setCurrentIndex(idx)
        self.cb_card.blockSignals(False)

        self.cb_tag.blockSignals(True)
        self.cb_tag.clear()
        self.cb_tag.addItem("Todas las categorías", None)
        for tag in category_service.ensure_default_tags(db, self.user.id):
            self.cb_tag.addItem(tag.name, tag.id)
        if cur_tag is not None:
            idx = self.cb_tag.findData(cur_tag)
            if idx >= 0:
                self.cb_tag.setCurrentIndex(idx)
        self.cb_tag.blockSignals(False)

    def _period_date_from(self) -> date | None:
        today = date.today()
        p = self.cb_period.currentData()
        if p == "THIS_MONTH":
            return date(today.year, today.month, 1)
        if p == "30D":
            return today - timedelta(days=30)
        if p == "90D":
            return today - timedelta(days=90)
        if p == "365D":
            return today - timedelta(days=365)
        return None

    def refresh(self):
        self._clear_totals()
        db = SessionLocal()
        try:
            self._populate_dynamic_filters(db)
            code = self.user.currency_code or "CLP"

            txs = transaction_service.get_transactions(
                db,
                self.user.id,
                exclude_pending=True,
                type_filter=self.cb_type.currentData(),
                category_filter=self.cb_group.currentData(),
                account_id=self.cb_card.currentData(),
                tag_id=self.cb_tag.currentData(),
                date_from=self._period_date_from(),
                search=self.txt_search.text(),
                limit=500,
            )

            total_in = sum(t.amount for t in txs if t.type == "INCOME")
            total_out = sum(t.amount for t in txs if t.type == "EXPENSE")
            net = total_in - total_out
            tf_count = sum(1 for t in txs if t.type == "TRANSFER")

            self.h_totals.addWidget(self._make_total_pill("INGRESOS", format_money(total_in, code), "#4ade80"))
            self.h_totals.addWidget(self._make_total_pill("EGRESOS", format_money(total_out, code), "#f87171"))
            self.h_totals.addWidget(
                self._make_total_pill(
                    "BALANCE",
                    format_money(net, code, show_sign=True),
                    "#4ade80" if net >= 0 else "#f87171",
                )
            )
            self.h_totals.addWidget(self._make_total_pill("REGISTROS", f"{len(txs)} ({tf_count} internos)", "#818cf8"))

            self.table.setRowCount(len(txs))
            for row, tx in enumerate(txs):
                self.table.setRowHeight(row, 42)
                self.table.setItem(row, 0, QTableWidgetItem(tx.transaction_date.strftime("%d/%m/%Y")))
                self.table.setItem(row, 1, QTableWidgetItem(tx.description))
                self.table.setItem(row, 2, QTableWidgetItem(tx.account.name if tx.account else "—"))
                type_lbl = get_tx_type_label(tx.type)
                if not account_service.affects_account_balance(tx, tx.account):
                    type_lbl += " (historial)"
                type_item = QTableWidgetItem(type_lbl)
                if not account_service.affects_account_balance(tx, tx.account):
                    type_item.setToolTip("Anterior a la fecha de corte de la tarjeta: no modifica el saldo actual.")
                self.table.setItem(row, 3, type_item)

                tag_txt = ", ".join(t.name for t in tx.tags) if tx.tags else "—"
                self.table.setItem(row, 4, QTableWidgetItem(tag_txt))

                if tx.type == "EXPENSE" and tx.category in BUDGET_GROUP_LABELS:
                    grp_txt = BUDGET_GROUP_LABELS[tx.category]
                elif tx.type == "TRANSFER":
                    grp_txt = "Interno"
                else:
                    grp_txt = "—"
                self.table.setItem(row, 5, QTableWidgetItem(grp_txt))

                if tx.type == "INCOME":
                    amt_txt = "+" + format_money(abs(tx.amount), code)
                    col = QColor("#4ade80")
                elif tx.type == "EXPENSE":
                    amt_txt = "-" + format_money(abs(tx.amount), code)
                    col = QColor("#f87171")
                elif tx.type == "TRANSFER":
                    prefix = "+" if tx.amount >= 0 else "-"
                    amt_txt = f"{prefix}{format_money(abs(tx.amount), code)}"
                    col = QColor("#38bdf8")
                else:
                    amt_txt = format_money(abs(tx.amount), code)
                    col = QColor("#94a3b8")

                item_amt = QTableWidgetItem(amt_txt)
                item_amt.setForeground(col)
                self.table.setItem(row, 6, item_amt)

                w_act = QWidget()
                ha = QHBoxLayout(w_act)
                ha.setContentsMargins(4, 2, 4, 2)
                ha.setSpacing(6)
                tx_id = tx.id

                btn_ed = QPushButton("Editar")
                btn_ed.setStyleSheet("padding: 4px 8px; font-size: 11px;")
                btn_ed.clicked.connect(lambda _, tid=tx_id: self._handle_edit(tid))
                ha.addWidget(btn_ed)

                btn_del = QPushButton("Eliminar")
                btn_del.setObjectName("btn_danger")
                btn_del.setStyleSheet("padding: 4px 8px; font-size: 11px;")
                btn_del.clicked.connect(lambda _, tid=tx_id: self._handle_delete(tid))
                ha.addWidget(btn_del)
                self.table.setCellWidget(row, 7, w_act)
        finally:
            db.close()

    def _handle_add(self, default_type: str):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            tags = category_service.ensure_default_tags(db, self.user.id)
        finally:
            db.close()

        if not accounts:
            QMessageBox.warning(self, "Sin tarjetas", "Agrega una tarjeta primero.")
            return

        dlg = TransactionFormDialog(self.user, accounts, tags, default_type=default_type, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                transaction_service.ingest_transaction(db, self.user, TransactionCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            self.refresh()
            if self.on_data_changed:
                self.on_data_changed()

    def _handle_edit(self, tx_id: int):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            tags = category_service.ensure_default_tags(db, self.user.id)
            txs = transaction_service.get_transactions(db, self.user.id, limit=1000)
            tx = next((t for t in txs if t.id == tx_id), None)
            if not tx:
                return
            dlg = TransactionFormDialog(self.user, accounts, tags, tx=tx, parent=self)
            accepted = dlg.exec() == QDialog.DialogCode.Accepted
            data = dlg.get_data() if accepted else None
        finally:
            db.close()

        if accepted and data:
            db = SessionLocal()
            try:
                transaction_service.update_transaction(
                    db,
                    self.user,
                    tx_id,
                    TransactionUpdate(
                        account_id=data["account_id"],
                        type=data["type"],
                        amount=data["amount"],
                        description=data["description"],
                        category=data["category"],
                        tag_ids=data["tag_ids"],
                        transaction_date=data["transaction_date"],
                        notes=data["notes"],
                    ),
                )
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            self.refresh()

    def _handle_delete(self, tx_id: int):
        reply = QMessageBox.question(
            self,
            "Eliminar",
            "¿Eliminar este movimiento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                transaction_service.delete_transaction(db, self.user, tx_id)
            finally:
                db.close()
            self.refresh()
            if self.on_data_changed:
                self.on_data_changed()

    def _handle_transfer(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()

        if len(accounts) < 2:
            QMessageBox.information(self, "Atención", "Necesitas al menos 2 tarjetas.")
            return

        dlg = InternalTransferDialog(self.user, accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.refresh()
