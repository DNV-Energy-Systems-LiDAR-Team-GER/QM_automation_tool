import math

from PyQt6.QtCore import QModelIndex, QPointF, QRect, QSize, Qt
from PyQt6.QtGui import QPainter, QPalette, QTextLayout, QTextOption
from PyQt6.QtWidgets import (
    QApplication,
    QLayout,
    QLayoutItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
)


class FlowLayout(QLayout):
    def __init__(self) -> None:
        super().__init__()
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(6)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._arrange(QRect(0, 0, width, 0), False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._arrange(rect, True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(
            margins.left() + margins.right(), margins.top() + margins.bottom()
        )

    def _arrange(self, rect: QRect, apply: bool) -> int:
        margins = self.contentsMargins()
        left = rect.x() + margins.left()
        right = rect.x() + rect.width() - margins.right()
        x = left
        y = rect.y() + margins.top()
        row_height = 0
        for item in self._items:
            size = item.sizeHint()
            if x > left and x + size.width() > right:
                x = left
                y += row_height + self.spacing()
                row_height = 0
            if apply:
                item.setGeometry(QRect(x, y, size.width(), size.height()))
            x += size.width() + self.spacing()
            row_height = max(row_height, size.height())
        return y - rect.y() + row_height + margins.bottom()


class WordWrapDelegate(QStyledItemDelegate):
    def __init__(self, no_wrap_columns: set[int], parent: QTableWidget) -> None:
        super().__init__(parent)
        self._no_wrap_columns = no_wrap_columns

    def _layout(
        self, text: str, option: QStyleOptionViewItem, width: int, column: int
    ) -> tuple[QTextLayout, float]:
        layout = QTextLayout(text.replace("\n", "\u2028"), option.font)
        text_option = QTextOption()
        text_option.setWrapMode(
            QTextOption.WrapMode.NoWrap
            if column in self._no_wrap_columns
            else QTextOption.WrapMode.WordWrap
        )
        layout.setTextOption(text_option)
        layout.beginLayout()
        height = 0.0
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(1, width))
            line.setPosition(QPointF(0, height))
            height += line.height()
        layout.endLayout()
        return layout, height

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        size = super().sizeHint(option, index)
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        _, height = self._layout(text, option, max(1, option.rect.width() - 8), index.column())
        size.setHeight(max(option.fontMetrics.height(), math.ceil(height)) + 8)
        return size

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        display = QStyleOptionViewItem(option)
        self.initStyleOption(display, index)
        style = display.widget.style() if display.widget else QApplication.style()
        text_rect = style.subElementRect(
            QStyle.SubElement.SE_ItemViewItemText, display, display.widget
        )
        text = display.text
        display.text = ""
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, display, painter, display.widget)
        layout, height = self._layout(text, display, text_rect.width(), index.column())
        role = (
            QPalette.ColorRole.HighlightedText
            if display.state & QStyle.StateFlag.State_Selected
            else QPalette.ColorRole.Text
        )
        painter.save()
        painter.setClipRect(text_rect)
        painter.setPen(display.palette.color(role))
        y = text_rect.y() + max(0, (text_rect.height() - height) / 2)
        layout.draw(painter, QPointF(text_rect.x(), y))
        painter.restore()
