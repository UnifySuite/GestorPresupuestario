"""
Transactions Views — Structure 5:
- CurrentMovementsView ("Clasificar"): Signature 1-by-1 Focus Card Stack with
  fly-out animation, 3+1 type buttons (Ingreso / Egreso / Neutro / Entre tarjetas),
  clickable category chips (max 3) in FlowLayout, card selector, and Solo historial badge.
- HistoryView ("Histórico"): Segmented filter bar, summary KPIs, search, and clean row-cards.
"""
from datetime import date, timedelta
from typing import Callable

from PyQt6.QtCore import QDate, Qt, pyqtSignal
from PyQt6.QtGui import QAction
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
    QSizePolicy,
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
from ui.animations import FlowLayout, animate_widget_fly_out
from ui.styles import get_palette


# ═══════════════════════════════════════════════════════════════════════════
# Reusable Category Multi-Select Dropdown (used inside Add/Edit Dialog)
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
                        self, "Límite", f"Máximo {settings.MAX_CATEGORIES_PER_TRANSACTION} categorías por movimiento."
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
        self.resize(340, 210)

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
                db, self.user_id, CategoryTagCreate(name=name, default_group=self.cb_group.currentData(), icon="")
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
        self.setMinimumSize(460, 400)
        self.resize(520, 460)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 18)
        lay.setSpacing(12)

        hdr = QHBoxLayout()
        lbl_hdr = QLabel("<b>Categorías (máx. 3 por movimiento)</b>")
        lbl_hdr.setWordWrap(True)
        hdr.addWidget(lbl_hdr, 1)
        btn_add = QPushButton("+ Nueva")
        btn_add.setObjectName("btn_primary")
        btn_add.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_add.clicked.connect(self._add)
        hdr.addWidget(btn_add)
        lay.addLayout(hdr)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 2, 4, 4)
        self.list_layout.setSpacing(8)
        scroll.setWidget(self.list_widget)
        lay.addWidget(scroll, 1)

        btn_close = QPushButton("Cerrar")
        btn_close.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)
        self._refresh()

    def _clear_list(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _refresh(self):
        self._clear_list()
        db = SessionLocal()
        try:
            tags = category_service.ensure_default_tags(db, self.user_id)
            if not tags:
                lbl_empty = QLabel("No hay categorías todavía. Crea una con '+ Nueva'.")
                lbl_empty.setObjectName("subtitle")
                lbl_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
                self.list_layout.addWidget(lbl_empty)
            else:
                for tag in tags:
                    row = QFrame()
                    row.setObjectName("inner_panel")
                    rl = QHBoxLayout(row)
                    rl.setContentsMargins(14, 10, 14, 10)
                    rl.setSpacing(10)

                    lbl_name = QLabel(f"<b>{tag.name}</b>")
                    lbl_name.setStyleSheet("font-size: 13px;")
                    rl.addWidget(lbl_name, 1)

                    lbl_grp = QLabel(BUDGET_GROUP_LABELS.get(tag.default_group, tag.default_group))
                    lbl_grp.setObjectName("pill_info")
                    lbl_grp.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                    rl.addWidget(lbl_grp)

                    btn_del = QPushButton("Eliminar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                    btn_del.setStyleSheet("padding: 5px 12px; font-size: 12px;")
                    tid = tag.id
                    btn_del.clicked.connect(lambda _, x=tid: self._delete(x))
                    rl.addWidget(btn_del)

                    self.list_layout.addWidget(row)
            self.list_layout.addStretch()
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
# Internal Transfer Dialog & Add/Edit Transaction Dialog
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
# View 1: Clasificar (Structure 5 Focus Card Deck — 1 at a time!)
# ═══════════════════════════════════════════════════════════════════════════
class CurrentMovementsView(QWidget):
    def __init__(
        self,
        user: User,
        on_data_changed: Callable | None = None,
        navigate_cb: Callable[[int], None] | None = None,
        notify_cb: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.on_data_changed = on_data_changed
        self.navigate_cb = navigate_cb
        self.notify_cb = notify_cb
        self._skipped_order: list[int] = []
        self._selected_tag_ids: list[int] = []
        self._chip_buttons: dict[int, QPushButton] = {}
        self._active_card_frame: QFrame | None = None

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(10)

        # Header
        h_head = QHBoxLayout()
        h_head.setContentsMargins(2, 4, 2, 0)
        v_t = QVBoxLayout()
        self.lbl_head = QLabel("Clasificar")
        self.lbl_head.setObjectName("title")
        self.lbl_sub = QLabel("Enfoque uno a uno · Elige tipo y hasta 3 categorías.")
        self.lbl_sub.setObjectName("subtitle")
        v_t.addWidget(self.lbl_head)
        v_t.addWidget(self.lbl_sub)
        h_head.addLayout(v_t, 1)

        btn_cats = QPushButton("Categorías")
        btn_cats.clicked.connect(self._manage_categories)
        h_head.addWidget(btn_cats)

        btn_tf = QPushButton("Entre tarjetas")
        btn_tf.clicked.connect(self._handle_transfer)
        h_head.addWidget(btn_tf)

        btn_add = QPushButton("+ Registrar")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._handle_add)
        h_head.addWidget(btn_add)
        outer.addLayout(h_head)

        # Scrollable centered deck container
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.stage_widget = QWidget()
        self.stage_layout = QVBoxLayout(self.stage_widget)
        self.stage_layout.setContentsMargins(0, 8, 0, 16)
        self.stage_layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)
        scroll.setWidget(self.stage_widget)
        outer.addWidget(scroll, 1)

        self.refresh()

    def _clear_stage(self):
        while self.stage_layout.count():
            item = self.stage_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                while item.layout().count():
                    sub = item.layout().takeAt(0)
                    if sub.widget():
                        sub.widget().deleteLater()

    def refresh(self):
        self._clear_stage()
        self._chip_buttons.clear()
        self._active_card_frame = None
        pal = get_palette()

        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            tags = category_service.ensure_default_tags(db, self.user.id)
            pending = transaction_service.get_pending_transactions(db, self.user.id)
            code = self.user.currency_code or "CLP"

            if not pending:
                self.lbl_head.setText("Clasificar")
                self.lbl_sub.setText("Bandeja al día.")
                empty = QFrame()
                empty.setObjectName("card")
                empty.setMinimumWidth(520)
                empty.setMaximumWidth(620)
                el = QVBoxLayout(empty)
                el.setContentsMargins(36, 44, 36, 44)
                el.setSpacing(10)
                el.setAlignment(Qt.AlignmentFlag.AlignCenter)

                lt = QLabel("Bandeja al día")
                lt.setStyleSheet("font-size: 20px; font-weight: 800;")
                lt.setAlignment(Qt.AlignmentFlag.AlignCenter)
                ls = QLabel("Todos tus movimientos están ordenados y tus métricas actualizadas.")
                ls.setObjectName("subtitle")
                ls.setWordWrap(True)
                ls.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lt)
                el.addWidget(ls)

                hb = QHBoxLayout()
                hb.addStretch()
                b_res = QPushButton("Ver Resumen")
                b_res.clicked.connect(lambda: self.navigate_cb(1) if self.navigate_cb else None)
                hb.addWidget(b_res)
                b_mail = QPushButton("Sincronizar correos")
                b_mail.setObjectName("btn_primary")
                b_mail.clicked.connect(lambda: self.navigate_cb(6) if self.navigate_cb else None)
                hb.addWidget(b_mail)
                hb.addStretch()
                el.addSpacing(8)
                el.addLayout(hb)
                self.stage_layout.addWidget(empty)
            else:
                # Apply skipped rotation order cleanly
                pending_ids = [t.id for t in pending]
                self._skipped_order = [tid for tid in self._skipped_order if tid in pending_ids]
                ordered = [t for t in pending if t.id not in self._skipped_order] + [
                    next(t for t in pending if t.id == tid) for tid in self._skipped_order
                ]
                cur = ordered[0]
                self.lbl_head.setText(f"Pendiente 1 de {len(ordered)}")
                self.lbl_sub.setText("Clasifica esta tarjeta y pasa automáticamente a la siguiente.")

                self._build_focus_card(cur, accounts, tags, code, len(ordered), pal)
        finally:
            db.close()

        if self.on_data_changed:
            self.on_data_changed()

    def _build_focus_card(
        self,
        tx: Transaction,
        accounts: list[Account],
        tags: list[CategoryTag],
        code: str,
        total_pending: int,
        pal: dict[str, str],
    ):
        acc_map = {a.id: a for a in accounts}
        tag_map = {t.id: t for t in tags}
        self._selected_tag_ids = [t.id for t in tx.tags][: settings.MAX_CATEGORIES_PER_TRANSACTION]

        wrapper = QWidget()
        wrapper.setMinimumWidth(420)
        wrapper.setMaximumWidth(680)
        wrapper.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        w_lay = QVBoxLayout(wrapper)
        w_lay.setContentsMargins(0, 0, 0, 0)
        w_lay.setSpacing(0)

        card = QFrame()
        card.setObjectName("deck_card")
        self._active_card_frame = card
        cl = QVBoxLayout(card)
        cl.setContentsMargins(26, 24, 26, 22)
        cl.setSpacing(14)

        # Top pills: Date + Source | Solo historial / Afecta saldo
        top = QHBoxLayout()
        top.setSpacing(8)
        dt_txt = tx.occurred_at.strftime("%d/%m/%Y %H:%M") if tx.occurred_at else tx.transaction_date.strftime("%d/%m/%Y")
        src_txt = tx.source_email if tx.source_email else "Manual"
        lbl_meta = QLabel(f"{dt_txt} · {src_txt}")
        lbl_meta.setObjectName("pill_info")
        top.addWidget(lbl_meta)
        top.addStretch()

        lbl_hist = QLabel("")
        lbl_hist.setObjectName("pill_info")
        top.addWidget(lbl_hist)
        cl.addLayout(top)

        # Description & Big Amount
        lbl_desc = QLabel(tx.description)
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 19px; font-weight: 800;")
        cl.addWidget(lbl_desc)

        lbl_amt = QLabel(format_money(abs(tx.amount), code))
        lbl_amt.setStyleSheet(f"font-size: 32px; font-weight: 800; color: {pal['green'] if tx.type == 'INCOME' else pal['red']};")
        cl.addWidget(lbl_amt)

        # 4 Type Buttons: Ingreso | Egreso | Neutro | Entre tarjetas (FlowLayout so text never clips)
        t_container = QWidget()
        t_container.setStyleSheet("background: transparent;")
        t_flow = FlowLayout(t_container, margin=0, h_spacing=8, v_spacing=8)
        t_grp = QButtonGroup(card)

        btn_inc = QPushButton("Ingreso")
        btn_inc.setObjectName("type_income")
        btn_inc.setCheckable(True)
        btn_exp = QPushButton("Egreso")
        btn_exp.setObjectName("type_expense")
        btn_exp.setCheckable(True)
        btn_neu = QPushButton("Neutro")
        btn_neu.setObjectName("type_neutral")
        btn_neu.setCheckable(True)
        btn_tf = QPushButton("Entre tarjetas")
        btn_tf.setObjectName("type_neutral")
        btn_tf.setCheckable(True)
        btn_tf.setVisible(len(accounts) >= 2)

        for b in (btn_inc, btn_exp, btn_neu, btn_tf):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            b.setMinimumWidth(96)
            t_grp.addButton(b)
            if b.isVisible():
                t_flow.addWidget(b)

        if tx.type == "INCOME":
            btn_inc.setChecked(True)
        elif tx.type == "NEUTRAL":
            btn_neu.setChecked(True)
        else:
            btn_exp.setChecked(True)
        cl.addWidget(t_container)

        # Category Chips (FlowLayout, max 3)
        lbl_cat_hdr = QLabel(f"CATEGORÍAS ({len(self._selected_tag_ids)}/{settings.MAX_CATEGORIES_PER_TRANSACTION})")
        lbl_cat_hdr.setObjectName("metric_lbl")
        cl.addWidget(lbl_cat_hdr)

        chips_container = QWidget()
        chips_container.setStyleSheet("background: transparent;")
        flow = FlowLayout(chips_container, margin=0, h_spacing=7, v_spacing=7)

        # Budget group selector (declared early so chip toggles can auto-update it)
        cb_group = QComboBox()
        for gcode in ("FIXED", "PERSONAL", "SAVINGS"):
            cb_group.addItem(BUDGET_GROUP_LABELS[gcode], gcode)
        if tx.category in ("FIXED", "PERSONAL", "SAVINGS"):
            gi = cb_group.findData(tx.category)
            if gi >= 0:
                cb_group.setCurrentIndex(gi)
        else:
            cb_group.setCurrentIndex(1)

        def _on_chip_toggle(tid: int, checked: bool, btn_ref: QPushButton):
            if checked:
                if tid not in self._selected_tag_ids:
                    if len(self._selected_tag_ids) >= settings.MAX_CATEGORIES_PER_TRANSACTION:
                        btn_ref.blockSignals(True)
                        btn_ref.setChecked(False)
                        btn_ref.blockSignals(False)
                        if self.notify_cb:
                            self.notify_cb(f"Máximo {settings.MAX_CATEGORIES_PER_TRANSACTION} categorías por movimiento")
                        return
                    self._selected_tag_ids.append(tid)
                    if len(self._selected_tag_ids) == 1 and tid in tag_map:
                        gi2 = cb_group.findData(tag_map[tid].default_group)
                        if gi2 >= 0:
                            cb_group.setCurrentIndex(gi2)
            else:
                if tid in self._selected_tag_ids:
                    self._selected_tag_ids.remove(tid)
            lbl_cat_hdr.setText(f"CATEGORÍAS ({len(self._selected_tag_ids)}/{settings.MAX_CATEGORIES_PER_TRANSACTION})")

        for tag in tags:
            chip = QPushButton(tag.name)
            chip.setObjectName("tag_chip")
            chip.setCheckable(True)
            chip.setChecked(tag.id in self._selected_tag_ids)
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.toggled.connect(lambda chk, tid=tag.id, b=chip: _on_chip_toggle(tid, chk, b))
            flow.addWidget(chip)
            self._chip_buttons[tag.id] = chip

        btn_new_tag = QPushButton("+ Nueva")
        btn_new_tag.setObjectName("tag_chip")
        btn_new_tag.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_new_tag.clicked.connect(self._create_quick_tag)
        flow.addWidget(btn_new_tag)
        cl.addWidget(chips_container)

        # Card + Budget Group row
        row_sel = QHBoxLayout()
        row_sel.setSpacing(12)

        v_card = QVBoxLayout()
        v_card.setSpacing(4)
        l_c = QLabel("TARJETA")
        l_c.setObjectName("metric_lbl")
        v_card.addWidget(l_c)
        cb_card = QComboBox()
        for acc in accounts:
            cb_card.addItem(acc.name, acc.id)
        ci = cb_card.findData(tx.account_id)
        if ci >= 0:
            cb_card.setCurrentIndex(ci)
        v_card.addWidget(cb_card)
        row_sel.addLayout(v_card, 1)

        v_grp_wrap = QWidget()
        v_grp_wrap.setStyleSheet("background: transparent;")
        v_grp = QVBoxLayout(v_grp_wrap)
        v_grp.setContentsMargins(0, 0, 0, 0)
        v_grp.setSpacing(4)
        l_g = QLabel("BLOQUE EN RESUMEN")
        l_g.setObjectName("metric_lbl")
        v_grp.addWidget(l_g)
        v_grp.addWidget(cb_group)
        row_sel.addWidget(v_grp_wrap, 1)
        cl.addLayout(row_sel)

        # Internal transfer target panel (shown when "Entre tarjetas" is selected)
        tf_panel = QFrame()
        tf_panel.setObjectName("inner_panel")
        tf_lay = QHBoxLayout(tf_panel)
        tf_lay.setContentsMargins(12, 8, 12, 8)
        tf_lay.setSpacing(8)
        cb_tf_dir = QComboBox()
        cb_tf_dir.addItem("Hacia →", "OUT")
        cb_tf_dir.addItem("Desde ←", "IN")
        cb_tf_target = QComboBox()
        for acc in accounts:
            cb_tf_target.addItem(acc.name, acc.id)
        if len(accounts) > 1:
            for i, acc in enumerate(accounts):
                if acc.id != tx.account_id:
                    cb_tf_target.setCurrentIndex(i)
                    break
        tf_lay.addWidget(QLabel("Otra tarjeta:"))
        tf_lay.addWidget(cb_tf_dir)
        tf_lay.addWidget(cb_tf_target, 1)
        cl.addWidget(tf_panel)

        def _sync_ui():
            is_exp = btn_exp.isChecked()
            is_inc = btn_inc.isChecked()
            is_tf = btn_tf.isChecked()
            v_grp_wrap.setVisible(is_exp)
            tf_panel.setVisible(is_tf)
            amt_col = pal["green"] if is_inc else (pal["red"] if is_exp else pal["accent"])
            lbl_amt.setStyleSheet(f"font-size: 32px; font-weight: 800; color: {amt_col};")
            acc = acc_map.get(cb_card.currentData())
            if account_service.affects_account_balance(tx, acc):
                lbl_hist.setText("Afecta saldo")
                lbl_hist.setObjectName("pill_accent")
            else:
                lbl_hist.setText("Solo historial")
                lbl_hist.setObjectName("pill_info")
            lbl_hist.style().unpolish(lbl_hist)
            lbl_hist.style().polish(lbl_hist)

        for b in (btn_inc, btn_exp, btn_neu, btn_tf):
            b.toggled.connect(lambda _: _sync_ui())
        cb_card.currentIndexChanged.connect(lambda _: _sync_ui())
        _sync_ui()

        # Action Row: Descartar | Saltar | Clasificar y seguir
        act_row = QHBoxLayout()
        act_row.setSpacing(8)

        btn_del = QPushButton("Descartar")
        btn_del.setObjectName("btn_danger")
        btn_del.clicked.connect(lambda: self._discard_tx(tx.id))
        act_row.addWidget(btn_del)

        if total_pending > 1:
            btn_skip = QPushButton("Saltar")
            btn_skip.clicked.connect(lambda: self._skip_tx(tx.id))
            act_row.addWidget(btn_skip)

        act_row.addStretch()

        def _do_classify():
            if btn_inc.isChecked():
                chosen_type = "INCOME"
            elif btn_tf.isChecked():
                chosen_type = "TRANSFER"
            elif btn_neu.isChecked():
                chosen_type = "NEUTRAL"
            else:
                chosen_type = "EXPENSE"

            sel_card = cb_card.currentData()
            tgt_card = cb_tf_target.currentData() if chosen_type == "TRANSFER" else None
            if chosen_type == "TRANSFER" and tgt_card == sel_card:
                QMessageBox.warning(self, "Atención", "Elige una tarjeta distinta.")
                return

            payload = TransactionClassify(
                tx_type=chosen_type,
                budget_group=cb_group.currentData() if chosen_type == "EXPENSE" else None,
                tag_ids=list(self._selected_tag_ids),
                account_id=sel_card,
                target_account_id=tgt_card,
                transfer_direction=cb_tf_dir.currentData() or "OUT",
            )
            btn_ok.setEnabled(False)

            def _commit_and_next():
                db2 = SessionLocal()
                try:
                    transaction_service.classify_transaction(db2, self.user, tx.id, payload)
                except Exception as e:
                    QMessageBox.critical(self, "Error", str(e))
                    btn_ok.setEnabled(True)
                    return
                finally:
                    db2.close()
                if self.notify_cb:
                    self.notify_cb("Movimiento clasificado")
                self.refresh()

            animate_widget_fly_out(card, _commit_and_next)

        btn_ok = QPushButton("Clasificar y seguir" if total_pending > 1 else "Clasificar")
        btn_ok.setObjectName("btn_primary")
        btn_ok.setMinimumHeight(38)
        btn_ok.clicked.connect(_do_classify)
        act_row.addWidget(btn_ok)
        cl.addSpacing(4)
        cl.addLayout(act_row)

        w_lay.addWidget(card)

        # Subtle stacked depth bar when more cards remain behind
        if total_pending > 1:
            back_bar = QFrame()
            back_bar.setObjectName("deck_back")
            back_bar.setFixedHeight(14)
            bh = QHBoxLayout()
            bh.setContentsMargins(20, 0, 20, 0)
            bh.addWidget(back_bar)
            w_lay.addLayout(bh)

        self.stage_layout.addWidget(wrapper)

    def _skip_tx(self, tx_id: int):
        if tx_id in self._skipped_order:
            self._skipped_order.remove(tx_id)
        self._skipped_order.append(tx_id)
        if self._active_card_frame:
            animate_widget_fly_out(self._active_card_frame, self.refresh)
        else:
            self.refresh()

    def _discard_tx(self, tx_id: int):
        reply = QMessageBox.question(
            self, "Descartar", "¿Eliminar este movimiento pendiente?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                transaction_service.delete_transaction(db, self.user, tx_id)
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Movimiento descartado")
            self.refresh()

    def _create_quick_tag(self):
        dlg = NewCategoryDialog(self.user.id, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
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
            if self.notify_cb:
                self.notify_cb("Movimiento guardado")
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
            if self.notify_cb:
                self.notify_cb("Transferencia registrada")
            self.refresh()


# ═══════════════════════════════════════════════════════════════════════════
# View 2: Histórico (Structure 5 Segmented Pills + Clean Row-Cards)
# ═══════════════════════════════════════════════════════════════════════════
class HistoryView(QWidget):
    def __init__(
        self,
        user: User,
        on_data_changed: Callable | None = None,
        notify_cb: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.on_data_changed = on_data_changed
        self.notify_cb = notify_cb
        self._active_type: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(12)

        # Header + Segmented Type Pills
        h_head = QHBoxLayout()
        lbl_head = QLabel("Histórico")
        lbl_head.setObjectName("title")
        h_head.addWidget(lbl_head)
        h_head.addStretch()

        seg_bar = QFrame()
        seg_bar.setObjectName("seg_bar")
        seg_lay = QHBoxLayout(seg_bar)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(3)
        self._seg_group = QButtonGroup(self)
        for label, val in [
            ("Todos", None),
            ("Ingresos", "INCOME"),
            ("Egresos", "EXPENSE"),
            ("Entre tarjetas", "TRANSFER"),
            ("Neutros", "NEUTRAL"),
        ]:
            b = QPushButton(label)
            b.setObjectName("seg_btn")
            b.setCheckable(True)
            if val is None:
                b.setChecked(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, v=val: self._set_type_filter(v))
            self._seg_group.addButton(b)
            seg_lay.addWidget(b)
        h_head.addWidget(seg_bar)
        layout.addLayout(h_head)

        # KPI Strip + Action buttons
        self.h_totals = QHBoxLayout()
        self.h_totals.setSpacing(12)
        layout.addLayout(self.h_totals)

        # Filter Row + Quick-Add Row (split cleanly so buttons & combos never clip)
        f_row = QHBoxLayout()
        f_row.setSpacing(8)

        self.cb_period = QComboBox()
        self.cb_period.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cb_period.addItem("Todo", "ALL")
        self.cb_period.addItem("Este mes", "THIS_MONTH")
        self.cb_period.addItem("30 días", "30D")
        self.cb_period.addItem("3 meses", "90D")
        self.cb_period.addItem("1 año", "365D")
        self.cb_period.currentIndexChanged.connect(self.refresh)
        f_row.addWidget(self.cb_period)

        self.cb_card = QComboBox()
        self.cb_card.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cb_card.currentIndexChanged.connect(self.refresh)
        f_row.addWidget(self.cb_card)

        self.cb_group = QComboBox()
        self.cb_group.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cb_group.addItem("Todos los bloques", None)
        self.cb_group.addItem("Gasto Fijo", "FIXED")
        self.cb_group.addItem("Gasto Personal", "PERSONAL")
        self.cb_group.addItem("Ahorro", "SAVINGS")
        self.cb_group.currentIndexChanged.connect(self.refresh)
        f_row.addWidget(self.cb_group)

        self.cb_tag = QComboBox()
        self.cb_tag.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        self.cb_tag.currentIndexChanged.connect(self.refresh)
        f_row.addWidget(self.cb_tag)

        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Buscar...")
        self.txt_search.textChanged.connect(self.refresh)
        f_row.addWidget(self.txt_search, 1)
        layout.addLayout(f_row)

        act_bar = QHBoxLayout()
        act_bar.setSpacing(8)
        act_bar.addStretch()

        btn_inc = QPushButton("+ Ingreso")
        btn_inc.setObjectName("btn_success")
        btn_inc.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_inc.clicked.connect(lambda: self._handle_add("INCOME"))
        act_bar.addWidget(btn_inc)

        btn_exp = QPushButton("+ Egreso")
        btn_exp.setObjectName("btn_danger")
        btn_exp.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_exp.clicked.connect(lambda: self._handle_add("EXPENSE"))
        act_bar.addWidget(btn_exp)

        btn_tf = QPushButton("Entre tarjetas")
        btn_tf.setObjectName("btn_primary")
        btn_tf.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_tf.clicked.connect(self._handle_transfer)
        act_bar.addWidget(btn_tf)
        layout.addLayout(act_bar)

        # Scrollable Row-Cards List
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.rows_widget = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_widget)
        self.rows_layout.setContentsMargins(0, 2, 4, 12)
        self.rows_layout.setSpacing(8)
        scroll.setWidget(self.rows_widget)
        layout.addWidget(scroll, 1)

        self.refresh()

    def _set_type_filter(self, val: str | None):
        self._active_type = val
        self.refresh()

    def _clear_layout(self, lay):
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_kpi(self, label: str, val: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        vl = QVBoxLayout(f)
        vl.setContentsMargins(16, 12, 16, 12)
        vl.setSpacing(4)
        l1 = QLabel(label)
        l1.setObjectName("metric_lbl")
        l2 = QLabel(val)
        l2.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {color};")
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
        self._clear_layout(self.h_totals)
        self._clear_layout(self.rows_layout)
        pal = get_palette()

        db = SessionLocal()
        try:
            self._populate_dynamic_filters(db)
            code = self.user.currency_code or "CLP"

            txs = transaction_service.get_transactions(
                db,
                self.user.id,
                exclude_pending=True,
                type_filter=self._active_type,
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

            self.h_totals.addWidget(self._make_kpi("INGRESOS", format_money(total_in, code), pal["green"]))
            self.h_totals.addWidget(self._make_kpi("EGRESOS", format_money(total_out, code), pal["red"]))
            self.h_totals.addWidget(
                self._make_kpi("BALANCE", format_money(net, code, show_sign=True), pal["green"] if net >= 0 else pal["red"])
            )

            if not txs:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(24, 32, 24, 32)
                lbl = QLabel("Sin movimientos con estos filtros.")
                lbl.setObjectName("subtitle")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lbl)
                self.rows_layout.addWidget(empty)
            else:
                for tx in txs:
                    row_card = QFrame()
                    row_card.setObjectName("card")
                    rl = QHBoxLayout(row_card)
                    rl.setContentsMargins(16, 12, 16, 12)
                    rl.setSpacing(12)

                    left = QVBoxLayout()
                    left.setSpacing(3)
                    l_title = QLabel(f"<b>{tx.description}</b>")
                    l_title.setStyleSheet("font-size: 14px;")
                    left.addWidget(l_title)

                    meta_parts = [tx.transaction_date.strftime("%d/%m/%Y")]
                    if tx.account:
                        meta_parts.append(tx.account.name)
                    meta_parts.append(get_tx_type_label(tx.type))
                    if tx.type == "EXPENSE" and tx.category in BUDGET_GROUP_LABELS:
                        meta_parts.append(BUDGET_GROUP_LABELS[tx.category])
                    if tx.tags:
                        meta_parts.append(", ".join(t.name for t in tx.tags))
                    if not account_service.affects_account_balance(tx, tx.account):
                        meta_parts.append("Solo historial")

                    l_meta = QLabel(" · ".join(meta_parts))
                    l_meta.setObjectName("subtitle")
                    l_meta.setWordWrap(True)
                    left.addWidget(l_meta)
                    rl.addLayout(left, 1)

                    if tx.type == "INCOME":
                        amt_txt = "+" + format_money(abs(tx.amount), code)
                        col = pal["green"]
                    elif tx.type == "EXPENSE":
                        amt_txt = "-" + format_money(abs(tx.amount), code)
                        col = pal["red"]
                    elif tx.type == "TRANSFER":
                        prefix = "+" if tx.amount >= 0 else "-"
                        amt_txt = f"{prefix}{format_money(abs(tx.amount), code)}"
                        col = pal["accent"]
                    else:
                        amt_txt = format_money(abs(tx.amount), code)
                        col = pal["muted"]

                    l_amt = QLabel(amt_txt)
                    l_amt.setStyleSheet(f"font-size: 15px; font-weight: 800; color: {col};")
                    rl.addWidget(l_amt)

                    tx_id = tx.id
                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_ed.clicked.connect(lambda _, tid=tx_id: self._handle_edit(tid))
                    rl.addWidget(btn_ed)

                    btn_del = QPushButton("Quitar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_del.clicked.connect(lambda _, tid=tx_id: self._handle_delete(tid))
                    rl.addWidget(btn_del)

                    self.rows_layout.addWidget(row_card)

            self.rows_layout.addStretch()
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
            if self.notify_cb:
                self.notify_cb("Movimiento registrado")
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
            if self.notify_cb:
                self.notify_cb("Movimiento actualizado")
            self.refresh()

    def _handle_delete(self, tx_id: int):
        reply = QMessageBox.question(
            self, "Eliminar", "¿Eliminar este movimiento?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                transaction_service.delete_transaction(db, self.user, tx_id)
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Movimiento eliminado")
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
            if self.notify_cb:
                self.notify_cb("Transferencia registrada")
            self.refresh()
