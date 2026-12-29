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


from _utils import *
from contextlib import contextmanager

@contextmanager
def without_cursor_snapping(snapping_obj):
    snapping_obj._temp_no_cursor_snapping = True
    try:
        yield
    finally:
        snapping_obj._temp_no_cursor_snapping = False


class BoardSnappingMixin():


    def board_draw_snapping_targets(self, painter):
        if self.STNG.board_items_snapping:
            painter.save()
            if self.SNAPPING.show_point_targets:
                for target in self.SNAPPING.point_targets:
                    target.draw(self, painter)
            for target in self.SNAPPING.line_targets:
                target.draw(self, painter)

            for anchor in self.SNAPPING.anchors:
                anchor.draw(self, painter)
            painter.restore()

    def board_snapping_init(self):
        self.SNAPPING = SNAPPING = type('SnappingData', (), {})()
        SNAPPING.point_targets = list()
        SNAPPING.line_targets = list()
        SNAPPING.anchors = list()
        SNAPPING.line_anchors = list()
        SNAPPING.show_point_targets = False
        SNAPPING.anchors_sorted = False
        SNAPPING.activated_targets = list()
        SNAPPING.selection_box_board_mapped = None
        SNAPPING._temp_no_cursor_snapping = False

    def board_items_snapping_finish(self):
        SNAPPING = self.SNAPPING
        if self.STNG.board_items_snapping:
            self.show_center_label('snapping finished')
            SNAPPING.point_targets.clear()
            SNAPPING.line_targets.clear()
            SNAPPING.anchors.clear()
            SNAPPING.line_anchors.clear()
            SNAPPING.anchors_sorted = False
            SNAPPING.activated_targets.clear()

    def board_snapping_refresh_targets(self):
        SNAPPING = self.SNAPPING
        if self.STNG.board_items_snapping:
            SNAPPING.point_targets.clear()
            SNAPPING.line_targets.clear()
            SNAPPING.activated_targets.clear()

    def board_snapping_define_targets(self):
        # self.SNAPPING.point_targets.clear()
        # self.SNAPPING.line_targets.clear()

        canvas_self = self

        class SnappingTarget():
            class types():
                UNDEFINED = 0
                POINT = 1
                LINE = 2

            default_pen = QPen(QColor(220, 100, 100, 50), 1, Qt.DashLine)
            activated_pen = QPen(QColor(220, 100, 100, 250), 1, Qt.DashLine)

            def __init__(self, x_snapping, y_snapping):
                self.x_snapping = x_snapping
                self.y_snapping = y_snapping
                self.type = -1

                nones = [self.x_snapping, self.y_snapping].count(None)
                if nones == 2:
                    self.type = SnappingTarget.types.UNDEFINED
                elif nones == 1:
                    self.type = SnappingTarget.types.LINE
                elif nones == 0:
                    self.type = SnappingTarget.types.POINT

            def apply_target_metadata_to_pos(self, pos):
                if self.type == SnappingTarget.types.POINT:
                    return QPointF(self.x_snapping, self.y_snapping)
                elif self.type == SnappingTarget.types.LINE:
                    if self.x_snapping is None:
                        return QPointF(pos.x(), self.y_snapping)
                    elif self.y_snapping is None:
                        return QPointF(self.x_snapping, pos.y())

            def draw(self, canvas, painter):
                if self in canvas_self.SNAPPING.activated_targets:
                    painter.setPen(self.activated_pen)
                else:
                    painter.setPen(self.default_pen)

                if self.type == SnappingTarget.types.UNDEFINED:
                    pass

                elif self.type == SnappingTarget.types.POINT:
                    pos = canvas.board_MapToViewport(QPointF(self.x_snapping, self.y_snapping))
                    vertical = QPointF(0, 100)
                    horizontal = QPointF(100, 0)
                    painter.drawLine(pos - vertical, pos + vertical)
                    painter.drawLine(pos - horizontal, pos + horizontal)
                    rect = QRectF(0, 0, 25, 25)
                    rect.moveCenter(pos)
                    painter.drawRect(rect)

                elif self.type == SnappingTarget.types.LINE:
                    if self.x_snapping is None:
                        x = 0
                        y = self.y_snapping
                    elif self.y_snapping is None:
                        x = self.x_snapping
                        y = 0
                    pos = canvas.board_MapToViewport(QPointF(x, y))
                    canvas_rect = canvas.rect()
                    if self.x_snapping is None:
                        pos_y = pos.y()
                        painter.drawLine(QPointF(0, pos_y), QPointF(canvas_rect.width(), pos_y))
                    elif self.y_snapping is None:
                        pos_x = pos.x()
                        painter.drawLine(QPointF(pos_x, 0), QPointF(pos_x, canvas_rect.height()))

            def get_target_deactivation_dist(self, snap_pos, cursor_pos):
                dist = QVector2D()
                if self.type == SnappingTarget.types.POINT:
                    dist = QVector2D(snap_pos - cursor_pos)
                elif self.type == SnappingTarget.types.LINE:
                    if self.x_snapping is None:
                        dist = QVector2D(QPointF(0, snap_pos.y()) - QPointF(0, cursor_pos.y()))
                    elif self.y_snapping is None:
                        dist = QVector2D(QPointF(snap_pos.x(), 0) - QPointF(cursor_pos.x(), 0))
                return canvas_self.board_snapping_map_dist_to_viewport(dist).length()

        if not (self.SNAPPING.point_targets or self.SNAPPING.line_targets):
            if False:
                # debug data
                self.SNAPPING.point_targets = [
                    # SnappingTarget(0.0, 0.0),
                    # SnappingTarget(0.0, 500.0),
                    # SnappingTarget(100.0, 0.0),
                ]
                self.SNAPPING.line_targets = [
                    SnappingTarget(100.0, None),
                    SnappingTarget(None, 500.0),
                ]

            else:
                cf = self.LibraryData().current_folder()
                viewport_rect = self.rect()
                board_mapped_viewport_rect = self.board_MapRectToBoard(viewport_rect)
                def append_point(*args):
                    self.SNAPPING.point_targets.append(SnappingTarget(*args))
                def append_line(*args):
                    self.SNAPPING.line_targets.append(SnappingTarget(*args))
                self.SNAPPING.point_targets = []
                self.SNAPPING.line_targets = []
                for bi in cf.board.items_list:
                    if bi not in self.selected_items:
                        sa = bi.get_selection_area(canvas=self, apply_global_scale=False)
                        sa_br = sa.boundingRect()
                        if sa_br.intersects(board_mapped_viewport_rect):
                            # TODO: (24 мар 26) лэйаут создаётся так,
                            # что айтемы прилегают вплотную друг к другу,
                            # поэтому для одной и той же позициии может быть два таргета,
                            # и значит, надо как-то удалять дубликаты,
                            # Можно было бы воспользоваться свойстом лэйаута и брать только левые две точки
                            # у каждого айтема, и не брать превые две точки, но у каждого айтема разная ширина и высота,
                            # да и айтемы могут переместить на другое место, повернуть или отмасштабировать,
                            # и тогда это свойство уже не будет актуальным.
                            # (4 май 26) Но, если это свойство актуально, то перед добавлением таргета надо сравнивать его
                            # не со всем списком таргетов, а только с 4-мя последними добавленными
                            append_line(None, sa_br.top())
                            append_line(None, sa_br.bottom())
                            append_line(sa_br.left(), None)
                            append_line(sa_br.right(), None)

                            append_point(sa_br.left(), sa_br.top())
                            append_point(sa_br.left(), sa_br.bottom())
                            append_point(sa_br.right(), sa_br.top())
                            append_point(sa_br.right(), sa_br.bottom())

    def board_snapping_define_anchors(self, item):

        SNPG = self.SNAPPING

        class SnapAnchor():
            def __init__(self, item, offset, place):
                self.item = item
                self.offset = offset
                self.place = place

                self.snapped = False
                self.cursor_pos = None

            def draw(self, canvas, painter):
                point = self.place + self.offset
                point = canvas.board_MapToViewport(point)
                painter.setPen(QPen(Qt.white, 20))
                # painter.drawPoint(point)
                painter.drawText(point, 'A')


        if (not SNPG.anchors) or (SNPG.anchors and SNPG.anchors[0].item is not item):

            if len(self.selected_items) > 1:
                sb = self.selection_box
                self.selection_box_board_mapped = QPolygonF([
                                self.board_MapToBoard(sb[0]),
                                self.board_MapToBoard(sb[1]),
                                self.board_MapToBoard(sb[2]),
                                self.board_MapToBoard(sb[3]),
                            ])

                sa = self.selection_box_board_mapped
                SNPG.selection_box_board_mapped = self.selection_box_board_mapped

            else:
                sa = item.get_selection_area(canvas=self, apply_global_scale=False)
                SNPG.selection_box_board_mapped = None

            sa_br = sa.boundingRect()
            center = sa_br.center()
            SNPG.anchors = [
                SnapAnchor(item, sa_br.bottomLeft() - center, center),
                SnapAnchor(item, sa_br.topLeft() - center, center),

                # позиция этого якоря влияет на срабатывание его самого и других якорей,
                # поэтому они сортируются по близости к курсору позже
                SnapAnchor(item, QPointF(0, 0), center),

                SnapAnchor(item, sa_br.bottomRight() - center, center),
                SnapAnchor(item, sa_br.topRight() - center, center),
                SnapAnchor(item, sa[0] - center, center),
                SnapAnchor(item, sa[1] - center, center),
                SnapAnchor(item, sa[2] - center, center),
                SnapAnchor(item, sa[3] - center, center),
            ]

            SNPG.line_anchors = [
                SnapAnchor(item, QPointF(0, 0), center),

                SnapAnchor(item, (sa_br.topLeft() + sa_br.topRight())/2.0 - center, center),
                SnapAnchor(item, (sa_br.topRight() + sa_br.bottomRight())/2.0 - center, center),
                SnapAnchor(item, (sa_br.bottomRight() + sa_br.bottomLeft())/2.0 - center, center),
                SnapAnchor(item, (sa_br.bottomLeft() + sa_br.topLeft())/2.0 - center, center),

            ]
            # self.show_center_label(f'updating anchors for {item}')



    def board_items_scaling_snapping(self, cursor_mod, board_mapped_cursor_pos, cursor_pos_helper, proportional_scaling_mode):

        cursor_pos = scaling_vector = board_mapped_cursor_pos

        if self.SNAPPING._temp_no_cursor_snapping:
            return cursor_pos

        if not self.STNG.board_items_snapping:
            return cursor_pos

        if proportional_scaling_mode and cursor_mod:
            return cursor_pos

        SNPG = self.SNAPPING

        self.board_snapping_define_targets()
        ACTIVATION_DIST = self.STNG.board_snapping_activation_dist
        DESACTIVATION_DIST = ACTIVATION_DIST + 20.0

        SNPG.activated_targets = []

        if cursor_mod:

            def snap_core_func(st):
                dist = QVector2D(st.apply_target_metadata_to_pos(cursor_pos) - cursor_pos)
                snap_dist = self.board_snapping_map_dist_to_viewport(dist).length()
                if snap_dist < ACTIVATION_DIST:
                    return st.apply_target_metadata_to_pos(cursor_pos)
                return None

            if not proportional_scaling_mode:
                for st in SNPG.point_targets:
                    rv = snap_core_func(st)
                    if rv is not None:
                        SNPG.activated_targets.append(st)
                        return rv

            for st1 in SNPG.line_targets:
                rv1 = snap_core_func(st1)
                if rv1 is not None:
                    SNPG.activated_targets.append(st1)
                    for st2 in self.board_snapping_filter_perpendicular_lines(st1):
                        rv2 = snap_core_func(st2)
                        if rv2 is not None:
                            SNPG.activated_targets.append(st2)
                            return self.board_snapping_to_lines_combine_return_values(st1, st2, rv1, rv2)
                    return rv1

            return cursor_pos

        else:

            scaling_vector = QPointF(cursor_pos)

            def snap_core_func(st):
                dist = QVector2D(st.apply_target_metadata_to_pos(cursor_pos_helper) - cursor_pos_helper)
                snap_dist = self.board_snapping_map_dist_to_viewport(dist).length()
                if snap_dist < ACTIVATION_DIST:
                    # сначала я затупил и хотел вычислять точку пересечения вектора и линии,
                    # но нарисовав схему понял, что можно выехать за счёт использования пропорций в подобных треугольниках

                    if st.x_snapping is None:
                        # horizontal target line
                        current_dim_length = abs(scaling_vector.y())

                    elif st.y_snapping is None:
                        # vertical target line
                        current_dim_length = abs(scaling_vector.x())

                    if current_dim_length == 0.0:
                        return scaling_vector
                    else:
                        # расстояние до линии (по перпендикуляру)
                        target_dim_length = QVector2D(st.apply_target_metadata_to_pos(self.scaling_pivot_point) - self.scaling_pivot_point).length()
                        snapping_factor = target_dim_length/current_dim_length
                        snapped_scaling_vector = scaling_vector*snapping_factor
                        return snapped_scaling_vector
                return None

            # смысла проверять SNPG.point_target нет при включённых пропорциях

            for st1 in SNPG.line_targets:
                rv1 = snap_core_func(st1)
                if rv1 is not None:
                    # смысла снапится ко второй линии тоже нет,
                    # если мы работаем с пропорциональным масштабированием,
                    # поэтому сразу возвращаем значение
                    return rv1

            return cursor_pos


    def board_items_translation_snapping(self, board_mapped_cursor_pos):
        cursor_pos = board_mapped_cursor_pos

        if not self.STNG.board_items_snapping:
            return cursor_pos

        if not self.STNG.board_items_snapping_while_translating:
            return cursor_pos

        if self.CROSSBOARD.activated:
            return cursor_pos

        if not self.selected_items:
            self.show_center_label('skipping', error=True)
            # ситуация возникает, если начинаешь тащить айтем, который не был выделен перед этим
            # на самом деле это плохо, надо исправлять эти баги, но пока тут побудет костыль
            # (24 мар 26) TODO: избавиться от этого костыля
            return cursor_pos

        SNPG = self.SNAPPING
        item = self.selected_items[0]

        self.board_snapping_define_anchors(item)
        self.board_snapping_define_targets()

        ACTIVATION_DIST = self.STNG.board_snapping_activation_dist
        DESACTIVATION_DIST = ACTIVATION_DIST + 20.0

        # (7 май 26) TODO: вот это всё лучше отрефакторить позже,
        # потому что код писался изначально для поддержки снаппинга одного айтема,
        # а теперь их поддерживается несколько
        if len(self.selected_items) == 1:
            current_item_position = item.position
            item_start_position = item._position
        else:
            ce = SNPG.selection_box_board_mapped.boundingRect().center()
            cursor_delta = cursor_pos - self.start_translation_pos
            current_item_position = ce + cursor_delta
            item_start_position = ce

        def snap_core_func(st, anchors):
            for sa in anchors:
                snap_offset = sa.offset
                dist = QVector2D(st.apply_target_metadata_to_pos(snap_offset + current_item_position) - (snap_offset + current_item_position))
                snap_dist = self.board_snapping_map_dist_to_viewport(dist).length()
                if snap_dist < ACTIVATION_DIST:
                    if sa.snapped and st.get_target_deactivation_dist(sa.cursor_pos, cursor_pos) > DESACTIVATION_DIST:
                        sa.snapped = False
                        sa.cursor_pos = None
                        return cursor_pos
                    offset = QPointF(item_start_position) + snap_offset
                    snapped_cursor_pos = self.start_translation_pos - offset + st.apply_target_metadata_to_pos(cursor_pos)
                    if sa.cursor_pos is None:
                        sa.snapped = True
                        sa.cursor_pos = QPointF(cursor_pos)
                    return snapped_cursor_pos
            return None

        if not SNPG.anchors_sorted:
            self.board_snapping_sort_anchors(current_item_position, cursor_pos)
            SNPG.anchors_sorted = True

        self.board_snapping_sort_targets(current_item_position, cursor_pos)

        SNPG.activated_targets = []

        if False:
            for st in SNPG.point_targets:
                rv = snap_core_func(st, SNPG.anchors)
                if rv is not None:
                    SNPG.activated_targets.append(st)
                    return rv

        else:
            if SNPG.point_targets:
                closest_target = SNPG.point_targets[0]
                closest_anchor = SNPG.anchors[0]
                # self.show_center_label(f'{closest_target._dist_value}, {ACTIVATION_DIST}')
                if closest_target._dist_value < ACTIVATION_DIST*2:
                    snap_offset = closest_anchor.offset
                    offset = QPointF(item_start_position) + snap_offset
                    snapped_cursor_pos = self.start_translation_pos - offset + closest_target.apply_target_metadata_to_pos(cursor_pos)
                    return snapped_cursor_pos

        # return cursor_pos

        for st1 in SNPG.line_targets:
            rv1 = snap_core_func(st1, SNPG.line_anchors)
            if rv1 is not None:
                SNPG.activated_targets.append(st1)
                for st2 in self.board_snapping_filter_perpendicular_lines(st1):
                    rv2 = snap_core_func(st2, SNPG.line_anchors)
                    if rv2 is not None:
                        SNPG.activated_targets.append(st2)
                        return self.board_snapping_to_lines_combine_return_values(st1, st2, rv1, rv2)
                return rv1

        return cursor_pos

    def board_snapping_to_lines_combine_return_values(self, st1, st2, rv1, rv2):
        if st1.x_snapping is None:
            if st2.y_snapping is None:
                return QPointF(rv2.x(), rv1.y())
            else:
                Exception('')

        elif st1.y_snapping is None:
            if st2.x_snapping is None:
                return QPointF(rv1.x(), rv2.y())
            else:
                Exception('')

    def board_snapping_filter_perpendicular_lines(self, ref_target):
        filtered = []
        for lt in self.SNAPPING.line_targets:
            if ref_target.x_snapping is None:
                if lt.y_snapping is None:
                    filtered.append(lt)
            if ref_target.y_snapping is None:
                if lt.x_snapping is None:
                    filtered.append(lt)
        return filtered

    def board_snapping_sort_anchors(self, item_position, cursor_pos):
        self.SNAPPING.anchors.sort(key=lambda sa: QVector2D(sa.offset + item_position - cursor_pos).length())

    def board_snapping_sort_targets(self, item_position, cursor_pos):
        for st in self.SNAPPING.point_targets:
            st._dist_value = QVector2D(st.apply_target_metadata_to_pos(cursor_pos) - cursor_pos).length()
        for st in self.SNAPPING.line_targets:
            st._dist_value = QVector2D(st.apply_target_metadata_to_pos(cursor_pos) - cursor_pos).length()

        self.SNAPPING.point_targets.sort(key=lambda o: o._dist_value)
        self.SNAPPING.line_targets.sort(key=lambda o: o._dist_value)

    def board_snapping_map_dist_to_viewport(self, dist_vector):
        return dist_vector * QVector2D(self.canvas_scale_x, self.canvas_scale_y)











    def board_PTWS_init(self):
        # parameterized transform widget scaling
        self.PTWS = False
        self.PTWS_draw_monitor = False
        self.PTWS_scaling_active_point_index = None
        self.PTWS_scaling_active_point_pos = QPointF()

    def board_SCALE_selected_items_draw_monitor(self, painter):
        if not self.PTWS_draw_monitor:
            return
        if self.selection_box is None:
            return
        if self.PTWS_scaling_active_point_index is None:
            return

        cursor_pos = self.mapFromGlobal(QCursor().pos())
        index = self.PTWS_scaling_active_point_index
        if index == 4:
            pivot_pos = self.__selection_box_qpolygon_centroid()
        else:
            pivot_pos = self.selection_box[index]

        painter.save()
        painter.setPen(QPen(Qt.red, 2))
        painter.drawLine(cursor_pos, pivot_pos)
        painter.restore()

    def __selection_box_qpolygon_centroid(self):
        c = QPointF(0, 0)
        for p in self.selection_box:
            c += p
        c /= 4.0
        return c

    def board_SCALE_selected_items_choose_nearest_corner(self):
        position = self.mapFromGlobal(QCursor().pos())
        if self.selection_box is not None:
            enumerated = list(enumerate(self.selection_box))
            enumerated.append((4, self.__selection_box_qpolygon_centroid()))
            diffs = {}
            for index, point in enumerated:
                diffs[index] = QVector2D(point - QPointF(position)).length()
            diffs = sorted(diffs.items(), key=lambda x: x[1])
            index = diffs[0][0]
            self.PTWS_scaling_active_point_index = index
            if index == 4:
                # выбираем первую, но по идее, можно было бы выбрать любую другую
                self.PTWS_scaling_active_point_pos = self.selection_box[0]
            else:
                self.PTWS_scaling_active_point_pos = self.selection_box[index]

    def board_SCALE_selected_items(self, up=False, down=False, toggle_monitor=False):

        if not self.selected_items:
            return self.show_center_label("Nothing selected")

        if (up or down):

            # in screen pixels
            VECTOR_LENGTH_FACTOR = self.STNG.one_key_selected_items_scaling_factor

            if up:
                pass

            elif down:
                VECTOR_LENGTH_FACTOR = -VECTOR_LENGTH_FACTOR

            self.PTWS = True
            self.board_SCALE_selected_items_choose_nearest_corner()

            direction = QVector2D(self.PTWS_scaling_active_point_pos -
                                    self.__selection_box_qpolygon_centroid()).normalized()
            direction *= VECTOR_LENGTH_FACTOR
            pos = self.PTWS_scaling_active_point_pos
            parameter_pos = pos + direction.toPointF()

            self.scaling_active_point_index = self.PTWS_scaling_active_point_index

            with without_cursor_snapping(self.SNAPPING):
                self.board_START_selected_items_SCALING(None)
                self.board_DO_selected_items_SCALING(parameter_pos)
                self.board_FINISH_selected_items_SCALING(None)

            self.board_SCALE_selected_items_choose_nearest_corner()
            self.PTWS = False

            # restore scale values signs, they may be corrupted by scaling one item with pivot in the center
            for item in self.selected_items:
                item.scale_x = math.copysign(item.scale_x, item._scale_x)
                item.scale_y = math.copysign(item.scale_y, item._scale_y)

        elif toggle_monitor:
            self.PTWS_draw_monitor = not self.PTWS_draw_monitor
            if self.PTWS_draw_monitor:
                self.board_SCALE_selected_items_choose_nearest_corner()
