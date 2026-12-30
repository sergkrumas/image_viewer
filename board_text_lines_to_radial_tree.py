# ##### BEGIN GPL LICENSE BLOCK #####
#
#  This program is free software; you can redistribute it and/or
#  modify it under the terms of the GNU General Public License
#  as published by the Free Software Foundation; either version 2
#  of the License, or (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program; if not, write to the Free Software Foundation,
#  Inc., 51 Franklin Street, Fifth Floor, Boston, MA 02110-1301, USA.
#
#  Author: Sergei Krumas (github.com/sergkrumas)
#
# ##### END GPL LICENSE BLOCK #####


# - (30 дек 26) написано на google gemini из поисковика по запросу:

    # Есть текстовые файлы, в них строки. Строки могут быть предварены символами пробелов или символами табуляции (символ табуляции считать за 4 пробела). Так вот, надо эти строки все просмотреть. Уровень вложенности той или иной строки зависит от количества пробелов в её начале. И таким образом через эти уровни вложенности формируется дерево. Так вот, надо это дерево построить на плоскости. Одна строка это одна нода. ноды-дети от ноды-родителя могут расходится радиально, а не обязательно строго вертикально. Не надо делать это на фреймворках, напиши скелет, который будет содержать функцию задания позиции, текста для ноды и создания связей между родителями и детьми. На Python пиши.

# - (30 дек 26) комментарий нейронки к коду:

    # Ключевые особенности реализации:
    # 1. Единый корень (ROOT): В текстовом файле может быть несколько строк без отступа (несколько корней). Технический узел ROOT в центре (0, 0) объединяет их в единую систему координат. Если в файле всегда один корень, логику можно легко сдвинуть на один уровень.
    # 2. Толерантность к кривым отступам: Использование стека (while stack[-1][0] >= indent) гарантирует, что дерево не сломается, даже если в одном месте автор файла сделал отступ в 2 пробела, а в другом — в 4 или 8.
    # 3. Защита от наложения веток: Угол для каждого дочернего элемента вычисляется не как 360° / количество_детей, а взвешивается по количеству конечных узлов (leaves_count). Широкие ветки получают больше места на окружности, а одиночные — меньше.




import math
from typing import List, Optional, Tuple


class Node:
    def __init__(self, text: str, level: int, node_id: int):
        self.id = node_id
        self.text = text
        self.level = level  # Уровень вложенности (отступы)
        self.parent: Optional["Node"] = None
        self.children: List["Node"] = []

        self.x: float = 0.0
        self.y: float = 0.0

        self._bi = None

        # Вспомогательное поле для расчета радиальной раскладки
        self.leaves_count: int = 0

    def add_child(self, child_node: "Node"):
        child_node.parent = self
        self.children.append(child_node)

    def set_position(self, x: float, y: float):
        self.x = x
        self.y = y

    def set_text(self, text: str):
        self.text = text

    def __repr__(self):
        return f"Node(id={self.id}, text='{self.text}', pos=({self.x:.2f}, {self.y:.2f}))"


class RadialTreeBuilder:
    def __init__(self, radius_step: float = 100.0):
        """
        :param radius_step: Расстояние между уровнями вложенности (шаг радиуса).
        """
        self.radius_step = radius_step
        # Фиктивный корневой узел, чтобы объединить несколько верхнеуровневых строк в одно дерево
        self.root = Node(text="ROOT", level=-1, node_id=0)
        self._id_counter = 1

    def parse_lines(self, lines: List[str]):
        """Парсит строки, определяет отступы и строит иерархию связей."""
        # Стек хранит пары: (уровень_отступа, объект_Node)
        stack: List[Tuple[int, Node]] = [(-1, self.root)]

        for raw_line in lines:
            # Пропускаем пустые строки
            if not raw_line.strip():
                continue

            # Заменяем табуляцию на 4 пробела
            normalized_line = raw_line.replace("\t", "    ")
            text = normalized_line.strip()
            indent = len(normalized_line) - len(normalized_line.lstrip(" "))

            new_node = Node(text=text, level=indent, node_id=self._id_counter)
            self._id_counter += 1

            # Ищем родителя: поднимаемся по стеку, пока не найдем узел с меньшим отступом
            while stack and stack[-1][0] >= indent:
                stack.pop()

            parent_node = stack[-1][1]
            parent_node.add_child(new_node)

            # Добавляем текущий узел в стек как потенциального родителя для следующих строк
            stack.append((indent, new_node))

    def _count_leaves(self, node: Node) -> int:
        """Рекурсивно считает количество листьев в поддереве для пропорционального деления углов."""
        if not node.children:
            node.leaves_count = 1
            return 1

        total = sum(self._count_leaves(child) for child in node.children)
        node.leaves_count = total
        return total

    def calculate_positions(self):
        """Запускает расчет радиальных координат для всего дерева."""
        self._count_leaves(self.root)
        self.root.set_position(0.0, 0.0)
        # Запускаем распределение детей по полному кругу (от 0 до 2*Pi)
        self._layout_radial(self.root, 0.0, 2 * math.pi, depth=0)

    def _layout_radial(
        self, node: Node, start_angle: float, end_angle: float, depth: int
    ):
        """Рекурсивно расставляет детей по дуге окружности."""
        if not node.children:
            return

        current_angle = start_angle
        angle_span = end_angle - start_angle
        next_depth = depth + 1
        radius = next_depth * self.radius_step

        for child in node.children:
            # Доля угла пропорциональна количеству листьев в ветке ребенка
            child_share = child.leaves_count / node.leaves_count
            child_angle_span = angle_span * child_share

            # Ставим ребенка ровно посередине выделенного ему сектора
            mid_angle = current_angle + (child_angle_span / 2.0)

            x = radius * math.cos(mid_angle)
            y = radius * math.sin(mid_angle)
            child.set_position(x, y)

            # Рекурсивно расставляем внуков внутри сектора этого ребенка
            self._layout_radial(
                child,
                current_angle,
                current_angle + child_angle_span,
                next_depth,
            )

            current_angle += child_angle_span

    def get_all_nodes(self) -> List[Node]:
        """Возвращает плоский список всех нод (кроме технического корня) для отрисовки."""
        result = []

        def traverse(n: Node):
            if n != self.root:
                result.append(n)
            for child in n.children:
                traverse(child)

        traverse(self.root)
        return result

    def get_edges(self) -> List[Tuple[Node, Node]]:
        """Возвращает список всех связей (родитель, ребенок) для отрисовки линий."""
        edges = []

        def traverse(n: Node):
            for child in n.children:
                edges.append((n, child))
                traverse(child)

        traverse(self.root)
        return edges


def main(input_lines=None, callback=None, radius_step=100.0):
    test = False
    if input_lines is None:
        test = True
        input_lines =  [
            "Главный проект",
            "    Бэкенд",
            "\t\tБаза данных",
            "\t\tAPI",
            "    Фронтенд",
            "        Верстка",
            "        Логика",
            "           Первое",
            "           Второе",
            "    Деплой",
        ]

    tree = RadialTreeBuilder(radius_step=radius_step)
    tree.parse_lines(input_lines)
    tree.calculate_positions()

    if test:
        for node in tree.get_all_nodes():
            print(node)

        for parent, child in tree.get_edges():
            print(
                f"[{parent.text}] ({parent.x:.1f}, {parent.y:.1f}) ---> [{child.text}] ({child.x:.1f}, {child.y:.1f})"
            )

    if callback is not None:
        callback(tree)

if __name__ == "__main__":
    main()
