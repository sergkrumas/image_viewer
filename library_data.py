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

from settings_handling import Settings
from commenting import CommentingLibraryDataMixin
from board import BoardLibraryDataMixin
from tagging import TaggingLibraryDataMixin

from collections import defaultdict
import datetime
import locale
import operator
import threading


__import__('builtins').__dict__['_'] = __import__('gettext').gettext

ThreadRuntimeData = namedtuple("ThreadData", "id current count ui_name time folder_data file_data progressive_grid_layout progressive_board_layout stage")

class MakingThumbnailsPreviewsStages():
    START = 0
    ITERATION_DONE = 1
    FINISH = 2

class ThumbnailsPreviewsThread(QThread):
    update_signal = pyqtSignal(object)
    threads_pool = []
    def __init__(self, folder_data, _globals, current_index_centered_order=False):
        QThread.__init__(self)
        self.needed_thread = True
        self.ui_name = folder_data.folder_path
        self.folder_data = folder_data
        images_data = folder_data.images_list
        in_process = images_data in [thread.images_data for thread in self.threads_pool]
        previews_done = folder_data.previews_done
        self.current_index_centered_order = current_index_centered_order
        if in_process or previews_done:
            # предотвращаем запуск второй копии треда
            self.images_data = []
            self.needed_thread = False
        else:
            self.images_data = images_data
        self.threads_pool.append(self)
        ############################################################
        self.update_signal.connect(lambda data: _globals.main_window.update_signal_from_threads(data))
        self.progressive_grid_layout_enabled = _globals.ENABLE_PROGRESSIVE_GRID_LAYOUT_FOR_PREVIEWS
        self.progressive_board_layout_enabled = _globals.ENABLE_PROGRESSIVE_BOARD_LAYOUT

        self._pause_event = threading.Event()
        self._pause_event.set()  # изначально паузы нет (флаг поднят)
        self._is_cancelled = False

    def start(self):
        super().start(QThread.IdlePriority)

    def run(self):
        if self.needed_thread:
            LibraryData().make_thumbnails_and_previews(self.folder_data, self,
                do_progressive_grid_layout=self.progressive_grid_layout_enabled,
                do_progressive_board_layout=self.progressive_board_layout_enabled
            )

    def toggle(self):
        if self._pause_event.is_set():
            self.pause()
        else:
            self.resume()

    def pause(self):
        # следующая итерация уснёт на wait()
        self._pause_event.clear()
        self.folder_data.progressive_layout_pause = True

    def resume(self):
        # разблокирует wait()
        self._pause_event.set()
        self.folder_data.progressive_layout_pause = False

    def cancel(self):
        # разбудить, чтобы выйти из цикла
        self._is_cancelled = True
        self._pause_event.set()


class LibraryData(BoardLibraryDataMixin, CommentingLibraryDataMixin, TaggingLibraryDataMixin):

    NONE_FOLDER_NAME = "NONE FOLDER"

    def __new__(cls, _globals=None):
        if not hasattr(cls, 'instance'):
            cls.instance = super(LibraryData, cls).__new__(cls)
            locale.setlocale(locale.LC_ALL, "russian")
            i = cls.instance
            i._current_folder = None
            i.folders = []
            i.folderslist_scroll_offset = 0
            i.fav_folder = None
            i.viewed_list = []
            i.phantom_image = FileData("", None)
            i.phantom_image._is_phantom = True
            i.fav_folder = ...
            i.comments_folder = ...
            i.total_TIME = 0
            i.boardItemsTracking = True
            i.ThumbnailsPreviewsThread = ThumbnailsPreviewsThread

            if not i.globals.lite_mode:
                i.load_fav_list()
                i.load_comments_list()
                i.load_tags()
                i.load_session_file()
            i.load_boards()
            i.load_paths_for_forced_board_vertical_layout()
        return cls.instance

    def setBoardItemsTracking(self, value):
        # линков это не касается, только нод и прочих айтемов
        self.boardItemsTracking = value

    @classmethod
    def find_lost_files(cls):

        dl = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'
        drives = ['%s:' % d for d in dl if os.path.exists('%s:' % d)]
        for drive in drives:
            files_count = 0
            for cur_folder, dirs, files in os.walk(drive):
                files_count += len(files)
                print(cur_folder, len(files))
            print(drive, files_count)

    @staticmethod
    def get_content_path(folder_data):
        ci = folder_data.current_image()
        content_path = ci.filepath
        if not os.path.exists(content_path):
            if os.path.exists(folder_data.folder_path):
                content_path = folder_data.folder_path
            else:
                content_path = None
        return content_path

    def create_file_data(self, filepath, fod):
        fda = FileData(filepath, fod)
        fod.images_list.append(fda)
        return fda

    def find_file_data_with_filepath(self, filepath, fod):
        _filepath = os.path.normpath(filepath)
        for fda in fod.images_list:
            if fda.filepath != "" and fda.filepath == _filepath:
                return fda
        return None

    def find_file_data_with_filepath_or_create_it(self, filepath, fod, force_new=False):
        fda = self.find_file_data_with_filepath(filepath, fod)
        if fda is not None and not force_new:
            if not (fda.board_items and any(bool(bi._crop_data_stack) for bi in fda.board_items)):
                # тут может быть интересный случай,
                # когда найденный FileData может быть связан с айтемом,
                # который обрезали, и это значит,
                # что превьюшка у него будет изменена,
                # и тогда придётся создавать новый FileData
                return fda

        return self.create_file_data(filepath, fod)

    def update_progressbar(self):
        app = QApplication.instance()
        stray_icon = app.property("stray_icon")
        tray_icon_animation_step = app.property('tray_icon_animation_step')
        if stray_icon and tray_icon_animation_step:
            tray_icon_animation_step()

    def remove_progressbar(self):
        app = QApplication.instance()
        stray_icon = app.property("stray_icon")
        tray_icon_animation_reset = app.property('tray_icon_animation_reset')
        if stray_icon and tray_icon_animation_reset:
            tray_icon_animation_reset()

    def any_content(self):
        return bool(self.folders)

    def get_fav_folder(self):
        return self.fav_folder

    def create_folder_data(self, folder_label, folder_path, files, image_filepath=None, virtual=False, library_loading=False, make_current=True):

        folder_data = FolderData(folder_label, folder_path, files,
            image_filepath=image_filepath,
            virtual=virtual,
            library_loading=library_loading,
        )
        if make_current:
            # TODO: какая-то идиотия тут происходит. В список надо вставлять после проверки ниже, а не до; разобраться
            self.folders.append(folder_data)

        # виртуальные папки могут носить одинаковые названия, а названия как раз прописаны в folder_path
        if not virtual:
            # удаление дубликатов и копирование модификаторов с них
            for fd in LibraryData().folders[:]:
                if os.path.normpath(fd.folder_path) == os.path.normpath(folder_path):
                    if fd != folder_data:
                        # folder_data.set_modifiers(fd.get_modifiers())
                        LibraryData().folders.remove(fd)
                        to_print = f"dublicated folder item removed from LibraryData: {fd.folder_path}"
                        print(to_print)
                        # break
                        # иногда дубликатов получается больше, чем 2, поэтому break отменяется

        if make_current:
            self.make_folder_current(folder_data, write_view_history=False)

        if virtual:
            # вставляем виртуальные папки друг за другом, а не вразнобой
            n = 0
            for n, fd in enumerate(self.folders):
                if fd.virtual:
                    index = n+1
            self.folders.insert(n, folder_data)

        return folder_data

    def find_modifiers(self, path):
        for fd in LibraryData().folders:
            if fd.folder_path == path:
                return fd.get_modifiers()
        return ""

    def all_folders(self):
        return self.folders

    def get_NONE_folder(self):
        # sometimes self._current_folder returns None and it becomes the cause of applicaton crash at startup
        cl = self.__class__
        if not hasattr(cl, 'none_folder'):
            cl.none_folder = FolderData(self.NONE_FOLDER_NAME, "", [], virtual=True)
        return cl.none_folder

    def current_folder(self):
        if self._current_folder is None:
            return self.get_NONE_folder()
        else:
            return self._current_folder

    def remove_cross_fod(self, cross_fod):
        self.folders.remove(cross_fod)

    def before_current_image_changed(self):
        im = LibraryData().current_folder().current_image()
        im.store_ui_data()

    def after_current_image_changed(self):
        MW = self.globals.main_window
        im = LibraryData().current_folder().current_image()
        MW.show_image(im)
        im.load_ui_data()
        MW.set_window_title(MW.current_image_details())
        MW.update()

    def make_folder_current(self, folder_data, write_view_history=True):
        if folder_data not in self.folders:
            # (3 апр 26) такое происходит когда folder_data это NONE_FOLDER
            # нужно для загрузки досок-детей из файла в boards
            pass
        else:
            self._current_folder = folder_data
            if write_view_history:
                self.add_current_image_to_view_history()
            self.on_current_folder_changed()

    def on_current_folder_changed(self):
        mw = self.globals.main_window
        if mw and mw.viewer_modal:
            mw.leave_modal_viewer()
        if mw.is_board_page_active():
            mw.board_clear_all_selections()

    def go_to_folder_of_current_image(self):
        im = LibraryData().current_folder().current_image()
        path = None
        if os.path.exists(im.filepath):
            path = im.filepath
        else:
            path = os.path.dirname(im.filepath)
        LibraryData().handle_input_data(path)

    @staticmethod
    def is_supported_file(filepath):
        return LibraryData.is_interest_file(filepath)

    @staticmethod
    def is_gif_file(filepath):
        return filepath.lower().endswith(".gif")

    @staticmethod
    def is_webp_file(filepath):
        return filepath.lower().endswith(".webp")

    @staticmethod
    def is_svg_file(filepath):
        return filepath.lower().endswith((".svg", ".svgz"))

    @staticmethod
    def is_avif_file(filepath):
        return filepath.lower().endswith((".avif", ".avf", ".heif", ".heic"))

    @staticmethod
    def is_apng_file_animated(filepath):
        value = filepath.lower().endswith(('.apng', '.png')) and is_apng_file_animated(filepath)
        return value

    @staticmethod
    def is_webp_file_animated(filepath):
        return LibraryData().is_webp_file(filepath) and is_webp_file_animated(filepath)

    def shift_current_folder(self, delta):
        index = self.folders.index(self._current_folder)
        if index > 0:
            index += delta
        else:
            index = len(self.folders)-1
        self._current_folder = self.folders[index]

    def choose_previous_folder(self):
        # self.before_current_image_changed()
        self.shift_current_folder(-1)
        # self.after_current_image_changed()
        MW = self.globals.main_window
        MW.library_previews_list_active_item = None
        MW.waterfall_previews_list_active_item = None
        MW.library_page_scroll_autoset_or_reset()
        self.update_current_folder_previews_grids()
        MW.update_control_panel_label_text()
        self.on_current_folder_changed()
        MW.update()

    def choose_next_folder(self):
        # self.before_current_image_changed()
        self.shift_current_folder(1)
        # self.after_current_image_changed()
        MW = self.globals.main_window
        MW.library_previews_list_active_item = None
        MW.waterfall_previews_list_active_item = None
        MW.library_page_scroll_autoset_or_reset()
        self.update_current_folder_previews_grids()
        MW.update_control_panel_label_text()
        self.on_current_folder_changed()
        MW.update()

    def choose_doom_scroll(self):
        if len(self.folders) == [0, 1]:
            return
        self.before_current_image_changed()
        self.save_board_data()
        self.shift_current_folder(1)
        self.on_current_folder_changed()
        self.after_current_image_changed()
        self.load_board_data()
        ThumbnailsPreviewsThread(self.current_folder(), self.globals).start()
        MW = self.globals.main_window
        MW.update_control_panel_label_text()
        MW.update()

    def save_board_data(self):
        cf = self.current_folder()
        board = cf.board
        MW = self.globals.main_window
        board.scale_x = MW.canvas_scale_x
        board.scale_y = MW.canvas_scale_y
        board.origin = MW.canvas_origin
        MW.board_save_board_data(board, cf)

    def load_board_data(self):
        cf = self.current_folder()
        board = cf.board
        MW = self.globals.main_window
        if board.scale_x is None:
            MW.board_set_default_viewport_scale()
        else:
            MW.canvas_scale_x = board.scale_x
            MW.canvas_scale_y = board.scale_y
        if board.origin is None:
            MW.set_default_boardviewport_origin()
        else:
            MW.canvas_origin = board.origin
        MW.board_load_board_data(board, cf)
        MW.board_SetCallbacks()

    def delete_current_image(self, folder_data=None, force=False):
        MW = self.globals.main_window
        if folder_data is None:
            cf = self.current_folder()
        else:
            cf = folder_data
        ci = cf.current_image()
        if ci in cf.images_list: #служебные объекты FileData не находятся в списке
            if cf.virtual and not force:
                MW.show_center_label(_("Deleting images from virtual folders is not allowed"), error=True)
                return
            # prepare
            cf.set_current_index(max(0, cf.images_list.index(ci)-1))
            if not force:
                delete_to_recyclebin(ci.filepath)
                MW.show_center_label(_("File\n{0}\nremoved to recycle bin").format(ci.filepath))
            cf.images_list.remove(ci)
            # show next
            im_data = self.current_folder().current_image()
            if not force:
                MW.show_image(im_data)
                cf.current_image().load_ui_data()
                MW.set_window_title(MW.current_image_details())
            LibraryData.update_current_folder_previews_grids()
            if force:
                return ci
        else:
            MW.show_center_label(_("You're not allowed to delete this!"), error=True)
        MW.update()

    def show_that_imd_on_viewer_page(self, file_data):
        self.prepare_image_change(file_data)
        # change mode to preview
        MW = self.globals.main_window
        MW.change_page(MW.pages.VIEWER_PAGE)

    def prepare_image_change(self, file_data):
        fd = file_data.folder_data
        self._current_folder = fd
        self.on_current_folder_changed()
        fd._image_index = fd.images_list.index(file_data)

    def prepare_modal_viewer_mode(self, file_data):
        self.prepare_image_change(file_data)

    def show_next_image(self):
        MW = self.globals.main_window
        if MW.isBlockedByAnimation():
            return
        MW.hide_center_label()
        cf = LibraryData().current_folder()
        old_current = cf.current_image()
        cf.current_image().store_ui_data()
        old_center_pos = MW.image_center_position
        im_data = cf.next_image()
        MW.show_image(im_data)
        if MW.isAnimationEffectsAllowed():
            cf.current_image().load_ui_data(cp=old_center_pos)
        else:
            cf.current_image().load_ui_data()
        MW.set_window_title(MW.current_image_details())
        MW.update()
        if old_current == cf.current_image():
            self.globals.control_panel.quick_show()
        self.add_current_image_to_view_history()

    def show_previous_image(self):
        MW = self.globals.main_window
        if MW.isBlockedByAnimation():
            return
        MW.hide_center_label()
        cf = LibraryData().current_folder()
        old_current = cf.current_image()
        cf.current_image().store_ui_data()
        old_center_pos = MW.image_center_position
        im_data = cf.previous_image()
        MW.show_image(im_data)
        if MW.isAnimationEffectsAllowed():
            cf.current_image().load_ui_data(cp=old_center_pos)
        else:
            cf.current_image().load_ui_data()
        MW.set_window_title(MW.current_image_details())
        MW.update()
        if old_current == cf.current_image():
            self.globals.control_panel.quick_show()
        self.add_current_image_to_view_history()

    def jump_to_image(self, index, leave_history_record=True):
        MW = self.globals.main_window
        if MW.isBlockedByAnimation():
            return
        MW.hide_center_label()
        cf = LibraryData().current_folder()
        cf.current_image().store_ui_data()
        old_center_pos = MW.image_center_position
        cf.set_current_index(index)
        im_data = cf.current_image()
        MW.show_image(im_data)
        if MW.isAnimationEffectsAllowed():
            cf.current_image().load_ui_data(cp=old_center_pos)
        else:
            cf.current_image().load_ui_data()
        MW.set_window_title(MW.current_image_details())
        MW.update()
        MW.update_control_panel_label_text()
        if leave_history_record:
            self.add_current_image_to_view_history()

    def jump_to_first(self):
        cf = LibraryData().current_folder()
        if cf.images_list:
            self.jump_to_image(0)

    def jump_to_last(self):
        cf = LibraryData().current_folder()
        last_index = len(cf.images_list) - 1
        if cf.images_list:
            self.jump_to_image(last_index)

    def show_viewed_image(self, direction):
        if direction == ">":
            direction = -1
        elif direction == "<":
            direction = 1
        cf = LibraryData().current_folder()
        if not cf:
            return
        c_im = cf.current_image()
        viewed_list = self.get_viewed_list()
        if not viewed_list:
            return
        # print(viewed_list)
        index = viewed_list.index(c_im)
        index += direction
        try:
            if index < 0:
                raise Exception("")
            selected_im = viewed_list[index]
        except:
            MW = self.globals.main_window
            MW.show_center_label(_("you've reached the end of the viewing history"))
            return
        # if selected_im not in cf.images_list:
        #     return

        index = selected_im.folder_data.images_list.index(selected_im)

        # change folder if needed
        if cf is not selected_im.folder_data:
            self.before_current_image_changed()
            new_fd = selected_im.folder_data
            self._current_folder = new_fd
            self.after_current_image_changed()
            self.on_current_folder_changed()

        self.jump_to_image(index, leave_history_record=False)

    def get_viewed_list(self):
        folder_data = LibraryData().current_folder()
        if self.globals.USE_GLOBAL_LIST_VIEW_HISTORY:
            viewed_list = self.viewed_list
        else:
            viewed_list = folder_data.viewed_list
        return viewed_list

    def set_viewed_list(self, viewed_list):
        folder_data = LibraryData().current_folder()
        if self.globals.USE_GLOBAL_LIST_VIEW_HISTORY:
            obj = self
        else:
            obj = folder_data
        setattr(obj, 'viewed_list', viewed_list)

    def add_current_image_to_view_history(self):
        folder_data = LibraryData().current_folder()
        im = folder_data.current_image()
        viewed_list = self.get_viewed_list()
        if viewed_list and viewed_list[0] is im:
            return
        viewed_list.insert(0, im)
        viewed_list = viewed_list[:self.globals.VIEW_HISTORY_SIZE]
        self.set_viewed_list(viewed_list)

    def show_viewed_image_prev(self):
        self.show_viewed_image(">")

    def show_viewed_image_next(self):
        self.show_viewed_image("<")

    def delete_current_folder(self):
        MW = self.globals.main_window
        cf = self.current_folder()
        if cf.virtual:
            MW.show_center_label(_("You cannot delete virtual folders from the library"), error=True)
            return
        elif len(self.folders) == 1:
            create_virtual_folder = True
            vf = self.create_empty_virtual_folder()
            LibraryData().folders.remove(cf)
            self.make_folder_current(vf, write_view_history=False)
        else:
            LibraryData().choose_previous_folder()
            LibraryData().folders.remove(cf)
        LibraryData().store_session_file()
        MW.update()

    def update_current_folder(self):
        MW = self.globals.main_window
        cf = LibraryData().current_folder()
        if cf.virtual:
            return

        current_filepath = cf.current_image().filepath
        old_files_data = cf.images_list[:]
        cf.images_list.clear()

        files = LibraryData().list_interest_files(
            cf.folder_path,
            deep_scan=cf.deep_scan
        )
        cf.init_images(files, old_files_data=old_files_data)
        if cf.images_list:
            for file_data in cf.images_list:
                if file_data.filepath == current_filepath:
                    cf._image_index = cf.images_list.index(file_data)
                    break
            else:
                cf._image_index = 0
            cf.previews_done = False

            if MW.is_board_page_active():
                vertical = cf.board.force_vertical_layout or MW.STNG.board_vertical_items_layout
                PBP = cf.board.progressive_board_preparation
                MW.build_board_bounding_rect_to_board_data(cf)
                if vertical:
                    p = cf.board.bounding_rect.topRight()
                else:
                    p = cf.board.bounding_rect.bottomLeft()
                PBP.forward_offset = QPointF(p)
                PBP.backward_offset = QPointF(p)

            ThumbnailsPreviewsThread(cf, self.globals).start()
        else:
            cf._image_index = 0

        if MW.is_viewer_page_active():

            # TODO: это, пожалуй, надо будет вызывать при смене страницы тоже
            MW.update_thumbnails_row_relative_offset(cf, only_set=True)

        MW.show_center_label(_("Updated"))
        MW.update()

    @staticmethod
    def get_session_filepath():
        filepath = os.path.join(os.path.dirname(__file__), "user_data", LibraryData().globals.SESSION_FILENAME)
        create_pathsubfolders_if_not_exist(os.path.dirname(filepath))
        return filepath

    @staticmethod
    def load_session_file():
        if LibraryData().globals.lite_mode:
            return
        data = []
        path = LibraryData().get_session_filepath()
        fields = [
            "folder_path",
            "content_hash",
            "modifiers",
            "separator_field",
        ]
        SR = namedtuple("SessionRecord", fields)
        if os.path.exists(path):
            errors = False
            print("loading session data")
            with open(path, "r", encoding="utf8") as session_file:
                txt_data = session_file.read()
                try:
                    elements = txt_data.split("\n")
                    fields_count = SR._fields.__len__()
                    data = itertools.zip_longest(*(iter(elements),)*fields_count)
                    data = [SR(*item) for item in data]
                except:
                    errors = True
            if errors:
                to_print = f'Session file is broken and should be removed {path}'
                print(to_print)
                # очень интересно посмотреть на повреждения, поэтому файл пока что не удаляется
                # os.remove(path)
        for item in data:
            if os.path.exists(item.folder_path):
                msg = f"LIBRARY LOADING: Reading folder data in {item.folder_path}"
                print(msg)
                LibraryData().handle_input_data(
                    item.folder_path,
                    pre_load=True,
                    content_hash=item.content_hash,
                    modifiers=item.modifiers,
                    library_loading=True,
                )
        if LibraryData().globals.is_path_exists:
            # сохраняем заново, чтобы отвалилось всё то,
            # что не удалось корректно открыть в handle_input_data
            # print('store session data after loading')
            LibraryData().store_session_file()

    @staticmethod
    def store_session_file():
        if LibraryData().globals.lite_mode:
            return
        # TODO здесь из-за f_d.current_image().filepath может быть баг,
        # когда папка не сохранится, потому что данных нет
        folders_list = []
        for fd in LibraryData().folders:
            filepath = fd.current_image().filepath
            ok_1 = not fd.virtual
            ok_2 = bool(filepath)
            if all((ok_1, ok_2)):
                folders_list.append(fd)
        data_to_out = []
        for fd in folders_list:
            info_lines = (
                f'{fd.folder_path}',
                f'{fd.current_image().md5}',
                f'{fd.get_modifiers()}',
            )
            fd_data = "\n".join(info_lines)
            data_to_out.append(f'{fd_data}\n')
        data_to_write = "\n".join(data_to_out)
        with open(LibraryData().get_session_filepath(), "w+", encoding="utf8") as session_file:
            session_file.write(data_to_write)

    def get_fav_list_path(self):
        filepath = os.path.join(os.path.dirname(__file__), "user_data", self.globals.FAV_FILENAME)
        create_pathsubfolders_if_not_exist(os.path.dirname(filepath))
        return filepath

    def get_fav_files_list(self):
        ItemRecord = namedtuple("ItemRecord", "filepath md5 disk_size separator_field")
        files = []
        records = []
        if os.path.exists(self.get_fav_list_path()):
            print("loading favourite data")
            errors = False
            with open(self.get_fav_list_path(), "r", encoding="utf8") as fav_file:
                txt_data = fav_file.read()
                try:
                    elements = txt_data.split("\n")
                    fileds_count = ItemRecord._fields.__len__()
                    data = itertools.zip_longest(*(iter(elements),)*fileds_count)
                    for item in data:
                        item = ItemRecord(*item)
                        files.append(item.filepath)
                        records.append(item)
                except Exception as e:
                    errors = True
            if errors:
                _path = self.get_fav_list_path()
                to_print = f'Errors occured during reading file {_path}'
                print(to_print)
                # пока ещё не удаляем, мало ли что
                # os.remove(self.get_fav_list_path())
        return files, records

    def load_fav_list(self):
        files, __ = self.get_fav_files_list()
        self.fav_folder = self.create_folder_data(_("Favorites"), "", files, image_filepath=None, virtual=True)

    def store_fav_list(self):
        images = self.get_fav_virtual_folder().images_list
        data_to_out = []
        for im in images:
            info_lines = (
                f"{im.filepath}",
                f"{im.md5}",
                f"{im.disk_size}",
            )
            favi_data = "\n".join(info_lines)
            data_to_out.append(f'{favi_data}\n')
        data_to_write = "\n".join(data_to_out)
        with open(self.get_fav_list_path(), "w+", encoding="utf8") as fav_file:
            fav_file.write(data_to_write)

    def create_empty_virtual_folder(self):
        # создаётся одна виртуальная папка, чтобы приложение не крашилось при перелистывании страниц,
        # ведь код каждой из страниц подразумевает, что существует какая-то папка
        self.empty_virtual_folder = self.create_folder_data(_("OnAppStart virtual folder"), "", [], image_filepath=None, virtual=True, make_current=True)
        self.empty_virtual_folder.previews_done = True
        return self.empty_virtual_folder

    def get_comm_virutal_folder(self):
        return self.comments_folder

    def get_fav_virtual_folder(self):
        return self.fav_folder

    def fav_list_filepaths(self):
        return [a.filepath for a in self.get_fav_virtual_folder().images_list]

    def manage_favorite_list(self):
        # file_data = LibraryData().current_folder().current_image()
        file_data = self.globals.main_window.file_data
        if not file_data.filepath:
            return
        if not LibraryData.is_interest_file(file_data.filepath):
            return "rejected"
        fav_folder = self.get_fav_virtual_folder()
        if file_data.filepath in self.fav_list_filepaths():
            for im_data in self.get_fav_virtual_folder().images_list:
                if im_data.filepath == file_data.filepath:
                    break
            fav_folder.images_list.remove(im_data)
            self.store_fav_list()
            LibraryData.update_previews_grid(fav_folder)
            return "removed"
        else:
            fav_folder.images_list.append(file_data)
            self.store_fav_list()
            LibraryData.update_previews_grid(fav_folder)
            return "added"

    def is_in_fav_list(self, file_data):
        return file_data.filepath in self.fav_list_filepaths()

    @staticmethod
    def is_text_file(filepath):
        exts = (
            ".log",
            ".txt",
            ".url",
            ".ini",
            ".pyw",
            ".py",
            ".bat",
        )
        return filepath.lower().endswith(exts)

    @classmethod
    def audio_exts(cls):
        return (
            '.wav',
            '.mp3',
            '.aac',
            '.wma',
            '.ogg',
            '.m4a',
        )

    @classmethod
    def video_exts(cls):
        return (
            '.mp4',
            '.mkv',
            '.webm',
            '.avi',
            '.mov',
            '.flv',
            '.mpg',
            '.mpeg',
            '.m4v',
            '.m4p',
        )

    @classmethod
    @lru_cache(None)
    def _audio_video_exts(cls):
        return cls.audio_exts() + cls.video_exts()

    @classmethod
    def is_audio_video_file(cls, filepath):
        fl = filepath.lower()
        is_av = False
        is_video = fl.endswith(cls.video_exts())
        if is_video:
            is_av = True
        else:
            is_av = fl.endswith(cls._audio_video_exts())
        return is_av, is_video

    @staticmethod
    def is_interest_file(filepath):
        # поддерживаемые самим Qt форматы для чтения
            # >>> list(map(lambda x: x.data().decode(), QImageReader.supportedImageFormats()))
            # [
            #     'bmp',
            #     'cur',
            #     'gif',
            #     'icns',
            #     'ico',
            #     'jpeg',
            #     'jpg',
            #     'pbm',
            #     'pgm',
            #     'png',
            #     'ppm',
            #     'svg',
            #     'svgz',
            #     'tga',
            #     'tif',
            #     'tiff',
            #     'wbmp',
            #     'webp',
            #     'xbm',
            #     'xpm'
            # ]
            # дополнительно через QMovie поддерживаются форматы
                # .gif
                # .webp (animated)
        exts = (
            ".jpg", ".jpeg",
            ".jfif", # внутри jfif-файлы то же самое, что и внутри jpeg или jpg
            ".bmp",
            ".gif",
            ".png",
            ".tga",
            ".svg",
            ".svgz",
            ".ico",
            ".cur",
            ".tif", ".tiff",
            ".webp",
            ".avif", ".avf", ".heif", ".heic",
            ".apng",
        )
        return filepath.lower().endswith(exts)


    @classmethod
    def load_videoframe_via_ffmpeg(FFMPEG_PATH_EXE, video_path):
        cmd = [
            FFMPEG_PATH_EXE,
            "-ss", "2",
            "-i", video_path,
            "-vframes", "1",
            "-f", "image2pipe",
            "-vcodec", "png",
            "pipe:1"
        ]

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        bytes_out, bytes_err = proc.communicate()

        pixmap = QPixmap()
        pixmap.loadFromData(bytes_out)
        return pixmap

    @staticmethod
    def list_interest_files(folder_path, deep_scan=False, all_allowed=None, check_windows_explorer_window=False):
        filepaths = []
        if all_allowed is None:
            all_allowed = not Settings.get("browse_images_only")
        if os.path.exists(folder_path):
            if check_windows_explorer_window:
                for filepath in LibraryData.globals.explorer_paths:
                    filepath = os.path.normpath(filepath)
                    is_file = os.path.isfile(filepath)
                    if is_file and (LibraryData.is_interest_file(filepath) or all_allowed):
                        filepaths.append(filepath)
            if (not check_windows_explorer_window) or not filepaths:
                for cur_dir, dirs, files in os.walk(folder_path):
                    for name in files:
                        filepath = os.path.join(cur_dir, name)
                        if LibraryData.is_interest_file(filepath) or all_allowed:
                            filepaths.append(filepath)
                    if not deep_scan:
                        break
        return filepaths

    @classmethod
    def make_thumbnail(cls, Globals, file_data, source_pixmap):
        if file_data.is_video_filetype:
            source_pixmap = file_data.full_quality_video_frame
        THUMBNAIL_WIDTH = Globals.THUMBNAIL_WIDTH
        thumbnail = source_pixmap.scaled(THUMBNAIL_WIDTH, THUMBNAIL_WIDTH, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
        file_data.set_thumbnail(thumbnail)

    @classmethod
    def make_preview(cls, Globals, file_data, source_pixmap, original_pixmap_size, to_overrided_preview):

        if file_data.is_video_filetype:
            source_pixmap = file_data.full_quality_video_frame = FFMPEG.load_one_of_the_first_frames_from_video(
                Globals.main_window.STNG.ffmpeg_exe_filepath,
                file_data.filepath,
                Globals.FFMPEG_NOT_FOUND
            )
            original_pixmap_size = source_pixmap.size()

        ow = original_pixmap_size.width()
        oh = original_pixmap_size.height()

        if to_overrided_preview is None:
            file_data.source_width = ow
            file_data.source_height = oh

            if file_data.is_audio_video_filetype and not file_data.is_video_filetype:
                file_data.source_width = 500
                file_data.source_height = 500

            if file_data.is_svg_file:
                file_data.source_width *= DEFAULT_SVG_SCALE_FACTOR
                file_data.source_height *= DEFAULT_SVG_SCALE_FACTOR

        preview_height = int(oh*Globals.PREVIEW_WIDTH/ow) if ow > 0 else 0
        if to_overrided_preview is None:
            file_data.preview_size = QSize(Globals.PREVIEW_WIDTH, preview_height)
        if ow != 0:
            preview = source_pixmap.scaled(Globals.PREVIEW_WIDTH, preview_height, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            if to_overrided_preview is None:
                file_data.preview = preview
            else:
                to_overrided_preview._overrided_preview = preview
        else:
            file_data.preview = Globals.ERROR_PREVIEW_PIXMAP

    @classmethod
    def make_thumbnail_preview_kernel(cls, Globals, file_data, source, to_overrided_preview):
        if False:
            # thumbnail
            cls.make_thumbnail(Globals, file_data, source)
            # preview
            cls.make_preview(Globals, file_data, source, source.size(), to_overrided_preview)

        else:
            # preview
            cls.make_preview(Globals, file_data, source, source.size(), to_overrided_preview)
            # thumbnail
            cls.make_thumbnail(Globals, file_data, file_data.preview)

    @classmethod
    def make_thumbnails_and_previews(cls, folder_data, thread_instance, from_board_items=False,
                                                        do_progressive_grid_layout=False, do_progressive_board_layout=False,
                                                        board_loading=False):

        if thread_instance is not None and thread_instance.current_index_centered_order:
            current_image = folder_data.current_image()
            folder_data.modified_order_pivot_index = folder_data.current_image()
            images_list = list(get_index_centered_list(folder_data.images_list, folder_data.current_image()))
        else:
            folder_data.modified_order_pivot_index = None
            images_list = folder_data.images_list
        folder_data.previews_done = False
        image_count = len(images_list)
        Globals = cls.globals
        MW = Globals.main_window

        if thread_instance is not None:

            thread_instance.update_signal.emit(ThreadRuntimeData(
                int(id(thread_instance)),
                -1,
                -1,
                thread_instance.ui_name,
                LibraryData().total_TIME,
                folder_data,
                None,
                do_progressive_grid_layout,
                do_progressive_board_layout,
                MakingThumbnailsPreviewsStages.START
            ))
        else:
            if do_progressive_grid_layout:
                FolderData.PreviewsGrid.start_grids(folder_data)

            if do_progressive_board_layout:
                MW.board_progressive_layout_start(folder_data)

        for n, file_data in enumerate(images_list):
            if file_data.thumbnail != Globals.DEFAULT_THUMBNAIL:
                continue

            if thread_instance is not None:
                thread_instance._pause_event.wait()  # ждёт, пока не вызовут set()
                if thread_instance._is_cancelled:
                    break

                # switch to main thread
                thread_instance.msleep(1)

            start_time = time.time()
            if from_board_items:
                source = file_data.board_items[0].pixmap
                file_data.preview_error = False
            elif file_data.is_audio_video_filetype:
                source = Globals.AUDIO_VIDEO_PIXMAP
                file_data.preview_error = False
            elif not file_data.is_supported_filetype:
                source = Globals.NOT_SUPPORTED_PIXMAP
                file_data.preview_error = True
            else:
                try:
                    # try for .avif-files only
                    source = load_image_respect_orientation(file_data.filepath)
                    file_data.preview_error = False
                except:
                    source = QPixmap()
                    file_data.preview_error = True

            if source.isNull():
                source = Globals.ERROR_PREVIEW_PIXMAP
                file_data.preview_error = True

            cls.make_thumbnail_preview_kernel(Globals, file_data, source, None)

            pass_time = time.time() - start_time
            LibraryData().total_TIME += pass_time

            if MW.STNG.board_progressive_board_file_loading and board_loading:
                MW.board_loading_details_text = file_data.filepath[:]
                MW.update()
                processAppEvents(update_only=True)

            if thread_instance is not None:
                thread_instance.update_signal.emit(ThreadRuntimeData(
                    int(id(thread_instance)),
                    n+1,
                    image_count,
                    thread_instance.ui_name,
                    LibraryData().total_TIME,
                    folder_data,
                    file_data,
                    do_progressive_grid_layout,
                    do_progressive_board_layout,
                    MakingThumbnailsPreviewsStages.ITERATION_DONE
                ))
            else:
                if do_progressive_grid_layout:
                    FolderData.PreviewsGrid.step(folder_data, file_data)
                if do_progressive_board_layout:
                    Globals.main_window.board_progressive_fill_layout(folder_data, file_data)

        if thread_instance is not None:
            thread_instance.update_signal.emit(ThreadRuntimeData(
                int(id(thread_instance)),
                image_count,
                image_count,
                "",
                LibraryData().total_TIME,
                folder_data,
                None,
                do_progressive_grid_layout,
                do_progressive_board_layout,
                MakingThumbnailsPreviewsStages.FINISH
            ))
            if folder_data not in LibraryData().all_folders():
                thread_instance.update_signal.emit(None)
                return
        else:
            if do_progressive_grid_layout:
                FolderData.PreviewsGrid.finish_grids(folder_data)
            elif MW:
                cls.update_previews_grid(folder_data)
            if do_progressive_board_layout:
                MW.board_progressive_layout_finish(folder_data)

        folder_data.previews_done = True

    @classmethod
    def update_previews_grid(cls, folder_data):
        Globals = LibraryData().globals
        MW = Globals.main_window
        create_grid = FolderData.PreviewsGrid.create_grid

        if folder_data and folder_data.previews_done:
            create_grid(folder_data, MW.pages.LIBRARY_PAGE)
            create_grid(folder_data, MW.pages.WATERFALL_PAGE)

            if not Globals.ENABLE_PROGRESSIVE_GRID_LAYOUT_FOR_PREVIEWS:
                MW.waterfall_on_app_start_callback()
            MW.update()

    @classmethod
    def update_current_folder_previews_grids(cls):
        cf = LibraryData().current_folder()
        cls.update_previews_grid(cf)

    @classmethod
    def get_user_rotations_filepath(cls, folder_data):
        j = os.path.join
        n = os.path.normpath
        path = n(j(folder_data.folder_path, LibraryData().globals.USERROTATIONS_FILENAME))
        return path

    @classmethod
    def read_user_rotations_for_folder(cls, folder_data):
        filepath = cls.get_user_rotations_filepath(folder_data)
        data = []
        if os.path.exists(filepath):
            to_print = f"\treading image rotations in {filepath}"
            print(to_print)
            with open(filepath, "r", encoding="utf8") as f:
                txt_data = f.read()
                elements = txt_data.split("\n")
                fileds_count = 3
                data = itertools.zip_longest(*(iter(elements),)*fileds_count)
        def filter_rotation_data(value):
            try:
                value = int(value)
            except:
                value = 0
            if value not in [90, 180, 270]:
                value = 0
            return value
        return [(filename, filter_rotation_data(rotation_value)) for filename, rotation_value, empty_field in data]

    @classmethod
    def write_rotations_for_folder(cls):
        cf = LibraryData().current_folder()
        filepath = cls.get_user_rotations_filepath(cf)
        if os.path.exists(filepath):
            os.remove(filepath)
        data = []
        for file_data in cf.images_list:
            rotation = file_data.image_rotation
            if rotation != 0:
                dir_path = os.path.basename(file_data.filepath)
                imd_r_str = f"{dir_path}\n{rotation}\n"
                data.append(imd_r_str)
        if os.path.exists(filepath):
            # приходится вызвать, чтобы не было Permission Denied
            win32api.SetFileAttributes(filepath, win32con.FILE_ATTRIBUTE_NORMAL)

        with open(filepath, "w+", encoding="utf8") as f:
            f.write("\n".join(data))
            to_print = f'rotations written to: {filepath}'
            print(to_print)
        win32api.SetFileAttributes(filepath, win32con.FILE_ATTRIBUTE_HIDDEN)

    @staticmethod
    def handle_input_data(input_path,
                pre_load=False,
                content_hash=None,
                modifiers="",
                library_loading=False,
                check_windows_explorer_window=False,
                dragNdrop=False):

        # все пути приводим к единому виду, чтобы не было разных слэшей в путях,
        # из-за которых в библиотеке могут ходить разные дубликаты одной и той же папки
        input_path = os.path.normpath(input_path)

        Globals = LibraryData().globals
        MW = Globals.main_window
        if not pre_load:
            MW.handling_input = True
            MW.viewer_reset(simple=True)
            MW.activateWindow()
            processAppEvents()

        def back_to_current_on_fail():
            MW.handling_input = False
            ci = LibraryData().current_folder().current_image()
            MW.show_image(ci)
            # MW.show_startpage = not LibraryData().any_content()

        def close_app_if_empty():
            if not LibraryData().any_content():
                app = QApplication.instance()
                # app.exit()
                sys.exit()

        # analyze input
        fd = None
        if not os.path.exists(input_path):
            if not pre_load:
                QMessageBox.critical(None, "Error", f"Not exists:\n{input_path}")
                close_app_if_empty()
                back_to_current_on_fail()
                return

        is_file = os.path.isfile(input_path)
        if is_file:
            image_path = input_path
            folder_path = os.path.dirname(input_path)
        else:
            image_path = None
            folder_path = input_path
        if not modifiers:
            modifiers = LibraryData().find_modifiers(folder_path)
        files = LibraryData().list_interest_files(folder_path, deep_scan='-deep_scan' in modifiers, check_windows_explorer_window=check_windows_explorer_window)

        # creation
        if files:
            fd = LibraryData().create_folder_data(folder_path[:], folder_path, files, image_filepath=image_path, library_loading=library_loading)
            if modifiers:
                fd.set_modifiers(modifiers)
        else:
            if not pre_load:
                QMessageBox.critical(None, _("Error"), _("No interesting files to show in \n{0}").format(folder_path))
                close_app_if_empty()
                back_to_current_on_fail()
                return

        if fd and not pre_load:
            # ui prepare
            MW = Globals.main_window
            MW.handle_input_data_epilog_callback(MW, fd, is_file, input_path, dragNdrop)

        elif fd and pre_load and content_hash:
            for n, file_data in enumerate(fd.images_list):
                if compare_md5_strings(file_data.md5, content_hash):
                    fd.set_current_index(n)
                    break

        if not pre_load:
            MW.handling_input = False

    @classmethod
    def get_history_file_path(cls, filename):
        root = os.path.dirname(__file__)
        return os.path.join(root, "user_data", filename)

    @classmethod
    def write_history_file_base(cls, path, filename):
        history_file_path = cls.get_history_file_path(filename)
        create_pathsubfolders_if_not_exist(os.path.dirname(history_file_path))
        date = datetime.datetime.now().strftime("%d %b %Y %X")
        record = "%s %s\n" % (date, path)
        with open(history_file_path, "a+", encoding="utf8") as file:
            file.write(record)

    @classmethod
    def write_board_history_file(cls, path):
        cls.write_history_file_base(path, "board_history.log")

    @classmethod
    def read_board_history_file(cls, path_to_remove=None):
        filepath = cls.get_history_file_path("board_history.log")
        paths = dict()
        with open(filepath, "r", encoding="utf-8") as file:
            for line in file.readlines():
                line = line.strip()
                if line:
                    # в начале строки идёт дата, в которой всегда
                    # фиксированное количество пробелов - их-то мы здесь и пропускаем,
                    # подбираясь к индексу, с которого начинается путь к файлу
                    # print(line, '>')
                    i = line.index(" ", 12)
                    date = line[:i]
                    path = line[i:]
                    path = path.strip()
                    if path not in paths.values():
                        paths[date] = path
        if path_to_remove is None:
            return paths
        else:
            if path_to_remove in paths.keys():
                paths.pop(path_to_remove)
            data = "".join(("%s %s\n" % (date, path) for date, path in paths.items()))
            with open(filepath, "w+", encoding="utf-8") as file:
                file.write(data)

    @classmethod
    def write_history_file(cls, path):
        cls.write_history_file_base(path, "history.log")

    def show_finder_window(self):
        FinderWindow(self.globals.main_window).show()

    def retrieve_lost_records_in_favs(self):
        _, records = self.get_fav_files_list()
        lost_records = []
        for record in records:
            path = record.filepath
            if not os.path.exists(path):
                lost_records.append(
                    (record.md5, record.disk_size, record.filepath, 'fav')
                )
        return lost_records

    def scan_for_lost_records(self):
        pass

    @classmethod
    def add_image_to_folderdata(cls, image_path, folder_data):
        file_data = FileData(image_path, folder_data)
        folder_data.images_list.append(file_data)



class CrossboardData():

    def __new__(cls):
        if not hasattr(cls, 'instance'):
            cls.instance = super(CrossboardData, cls).__new__(cls)
            i = cls.instance
            i.current_item_index = 0
            i.current_board_index = 0
            i.children_boards_folder_data = []
            i.link_items_list = []
            i._link_slots_list = defaultdict(list)
            i.plugin_activated = False
            i.incoming_attachments_folderpath = ""
            i._cutcopy_buffer_list = []
            i._cutcopy_is_cut = False
            i._cutcopy_selection_center = QPointF(0.0, 0.0)
        return cls.instance

    def cut_items(self, items, selection_center):
        self.place_back_if_need()
        self._cutcopy_buffer_list = items[:]
        self._cutcopy_selection_center = selection_center
        self._cutcopy_is_cut = True
        if self._cutcopy_buffer_list:
            board = self._cutcopy_buffer_list[0]._board
            for bi in self._cutcopy_buffer_list:
                if bi in board.items_list:
                    board.items_list.remove(bi)
                if bi.file_data is not None:
                    if bi in bi.file_data.board_items:
                        bi.file_data.board_items.remove(bi)

    def copy_items(self, items, selection_center):
        self.place_back_if_need()
        self._cutcopy_buffer_list = items[:]
        self._cutcopy_selection_center = selection_center
        self._cutcopy_is_cut = False

    def cutcopy_buffer_status(self):
        if self._cutcopy_is_cut:
            msg = _('CutCopy buffer contains {} items')
            items_count = len(self._cutcopy_buffer_list)
            return msg.format(items_count)
        return None

    def place_back_if_need(self):
        if self._cutcopy_is_cut:
            if self._cutcopy_buffer_list:
                board = self._cutcopy_buffer_list[0]._board
                for bi in self._cutcopy_buffer_list:
                    if bi not in board.items_list:
                        board.items_list.append(bi)

    def clear_cutcopy_buffer(self):
        self._cutcopy_buffer_list.clear()
        self._cutcopy_is_cut = False

    def add_board_folder_data(self, fod):
        self.children_boards_folder_data.append(fod)

    def remove_board_folder_data(self, fod):
        self.children_boards_folder_data.remove(fod)

    @classmethod
    def load(cls, data, children):
        i = cls.instance
        i.children_boards_folder_data = children
        i.current_item_index = data.get('current_item_index', 0)
        i.current_board_index = data.get('current_board_index', 0)
        i.incoming_attachments_folderpath = data.get('incoming_attachments_folderpath', '')

    @classmethod
    def store(cls):
        i = cls.instance
        # i.children_boards_folder_data сохраняется отдельно
        data = {
            'current_item_index': i.current_item_index,
            'current_board_index': i.current_board_index,
            'incoming_attachments_folderpath': i.incoming_attachments_folderpath,
        }
        return data

    def acquire_board_index(self):
        self.current_board_index += 1
        return self.current_board_index

    def acquire_item_index(self):
        self.current_item_index += 1
        return self.current_item_index


class BoardNonAutoSerializedData():
    pass

class ProgressiveBoardPreparationData():

    def __init__(self):
        self.forward_offset = QPointF()
        self.backward_offset = QPointF()
        self.pivot_index = None
        self.direction = 1

class BoardData():

    def __init__(self, folder_data):

        ld = LibraryData()

        self.origin = None
        self.scale_x = None
        self.scale_y = None
        self.ready = False or ld.globals.ENABLE_PROGRESSIVE_BOARD_LAYOUT

        self.user_defined_places = []
        self.items_list = []

        self.force_vertical_layout = False

        self.plugin_filename = None

        self.bounding_rect = None

        self.referer_board_folder = None

        self._folder = folder_data

        self.current_item_index = 0
        self.current_item_group_index = 10 # первые 10 индексов начиная с нуля зарезервированы
        if ld.boardItemsTracking and LibraryData.NONE_FOLDER_NAME != folder_data.folder_label:
            self.crossboard_board_index = CrossboardData().acquire_board_index()
        else:
            self.crossboard_board_index = None

        self._item_ctrl_z_data = defaultdict(list)

        self.root_folder = None
        self.root_item = None

        self.nonAutoSerialized = BoardNonAutoSerializedData()

        self.progressive_board_preparation = ProgressiveBoardPreparationData()

        self.prepareBoardOnFileLoad = False

        self.generation_time = time.time()

    def acquire_item_index(self):
        self.current_item_index += 1
        return self.current_item_index

    def acquire_group_index(self):
        self.current_item_group_index += 1
        return self.current_item_group_index

class FolderData():

    CURRENT_ID = 0
    @classmethod
    def set_id(cls, obj):
        obj.id = cls.CURRENT_ID
        cls.CURRENT_ID += 1

    def __init__(self, folder_label, folder_path, files,
                    image_filepath=None,
                    virtual=False,
                    library_loading=False):

        super().__init__()

        self.set_id(self)

        if folder_path:
            # os.path.normpath makes "" in folder_path to "."
            self.folder_path = os.path.normpath(folder_path)
        else:
            self.folder_path = ""
        self.folder_name = os.path.basename(folder_path)
        self.folder_label = folder_label[:]
        self.virtual = virtual
        self.deep_scan = False

        self._image_index = -1
        self.before_index = -1
        self.images_list = []

        self.modified_order_pivot_index = None
        self.previews_done = False
        self.viewed_list = []
        self._images_list_selected = list()

        self.sort_type = "original"
        self.sort_type_reversed = False

        self.board = BoardData(self)

        self.preview_error = False
        self.tag_data = None

        self.relative_thumbnails_row_offset_x = 0
        self.absolute_board_thumbnails_row_offset_x = 0

        self.init_images(files, library_loading=library_loading)
        if image_filepath:
            image_filepath = os.path.normpath(image_filepath)
            for n, image in enumerate(self.images_list):
                if image.filepath == image_filepath:
                    self._image_index = n
            if self._image_index == -1:
                # it happens when image_filepath points to non-image file
                if self.images_list:
                    self.index = 0
                # raise Exception("Should never happen")
        else:
            self._image_index = 0

        self.PreviewsGrid.set_empty_grids(self)

        self.progressive_layout_pause = False

    def get_label_or_path(self):
        return self.folder_label or self.folder_path

    def check_insert_position(self, index):
        cf = self
        if index == 0:
            return True
        if index == len(cf.images_list):
            return True
        if cf.images_list[index]._selected:
            if index > 0 and not cf.images_list[index-1]._selected:
                return True
            else:
                return False
        return True

    def get_images_order_filepath(self):
        return os.path.normpath(os.path.join(self.folder_path, "viewer_order.ini"))

    def save_images_order(self):
        data_to_write = []
        for file_data in self.images_list:
            if file_data.md5:
                data_to_write.append(file_data.md5)
        data_to_write = "\n".join(data_to_write)
        filepath = self.get_images_order_filepath()

        if os.path.exists(filepath):
            # приходится вызвать, чтобы не было Permission Denied
            win32api.SetFileAttributes(filepath, win32con.FILE_ATTRIBUTE_NORMAL)

        with open(filepath, "w+", encoding="utf8") as file:
            file.write(data_to_write)


        win32api.SetFileAttributes(filepath, win32con.FILE_ATTRIBUTE_HIDDEN)
        MW = LibraryData().globals.main_window
        MW.show_center_label(_("Thumbnails order saved to disk"))

    def do_rearrangement(self, insert_index):

        # всегда првоеряемся перед делом
        if not self.check_insert_position(insert_index):
            return False

        length = len(self._images_list_selected)
        msg = f'{insert_index} {length}'
        # print(msg)

        insert_at_head = insert_index == 0
        insert_at_tail = insert_index == len(self.images_list)

        # special case handling
        if not insert_at_tail:
            special_case = False
            if self.images_list[insert_index]._selected:
                if insert_index > 0 and not self.images_list[insert_index-1]._selected:
                    insert_index -= 1
                    special_case = True
        # сначала запоминаем текущее изображение
        current_image = self.current_image()

        if insert_at_head or insert_at_tail:
            insert_index_element = None
        else:
            # надо запомнить позицию куда (около которой) будет вставка,
            # и на этой позиции надо найти элемент и запомнить его
            insert_index_element = self.images_list[insert_index]

        # все отмеченные элементы удалить из списка
        self.images_list = [im_data for im_data in self.images_list if not im_data._selected]

        if insert_index_element:
            # найти теперь новый индекс элемента, который запоминали
            insert_position = self.images_list.index(insert_index_element)

            if special_case:
                insert_position += 1
            a = self.images_list[:insert_position]
            b = self.images_list[insert_position:]

        result = []
        if insert_index_element:
            # добавить в этот индекс все удалённые элементы
            result.extend(a)
            result.extend(self._images_list_selected)
            result.extend(b)
        elif insert_at_head:
            result.extend(self._images_list_selected)
            result.extend(self.images_list)
        elif insert_at_tail:
            result.extend(self.images_list)
            result.extend(self._images_list_selected)

        for im_data in self._images_list_selected:
            im_data._selected = False
            im_data._touched = False
        self._images_list_selected.clear()

        self.images_list = result

        # текущей картинке восстанавливаем её статус текущей картинки
        self.set_current_index(self.images_list.index(current_image))

        self.sort_type = 'reordered'

        if Settings.get("autosave_on_reordering"):
            self.save_images_order()


        return True

    def find_in_prev(self, filepath, old_files_data):
        filepath = os.path.normpath(filepath)
        for file_data in old_files_data:
            if filepath == file_data.filepath:
                return file_data
        return None

    def init_images(self, files, old_files_data=None, library_loading=False):
        new_files_data = []
        for filepath in files:
            processAppEvents(update_only=False)
            if os.path.exists(filepath): # проверка нужна для папки Избранное
                fid = None
                if old_files_data:
                    fid = self.find_in_prev(filepath, old_files_data)
                if fid is None:
                    fid = FileData(filepath, self)
                    new_files_data.append(fid)
                else:
                    self.images_list.append(fid)
                LibraryData().update_progressbar()

        # добавляем новые файлы в конец списка
        self.images_list.extend(new_files_data)

        # INFO: Надо добавлять обратно те FileData,
        # которые нужны для представления файлов
        # находящихся за пределами текущей папки.
        # Это очень важно для досок,
        # потому что иначе сохранённые board-файлы
        # не смогут загрузится и при загрузке
        # будет происходить краш.
        if old_files_data:
            for fd in old_files_data:
                if fd not in self.images_list:
                    # INFO: отключаю необходимость проверять наличие файла по заданному пути,
                    # потому что файл может быть перенесён (а если он перенесён,
                    # то его можно потом найти с помощью специальной фичи уже реализованной),
                    # и тогда мы его потеряем, и получим ту же ситуацию снова 
                    if True or os.path.exists(fd.filepath):
                        self.images_list.append(fd)

        self.original_list = self.images_list[:]

        self.init_images_rotation_data()
        self.init_images_order_data()

        LibraryData().remove_progressbar()

    def init_images_rotation_data(self):
        if not self.virtual:
            items = LibraryData.read_user_rotations_for_folder(self)
            for file_data in self.images_list:
                for filename, value in items:
                    if file_data.filename == filename:
                        file_data.image_rotation = value

    def init_images_order_data(self):
        self.sort_type = "original"
        self.sort_type_reversed = False
        images_order_filepath = self.get_images_order_filepath()
        if os.path.exists(images_order_filepath):
            hashes = []
            with open(images_order_filepath, "r", encoding="utf8") as file:
                hashes = file.read().split("\n")
            if hashes:
                found_images = []
                for hash_value in hashes:
                    self._find_image_by_hash_and_retrieve(hash_value, found_images)

                images_left_list = self.images_list[:]
                result = []
                result.extend(found_images)
                result.extend(images_left_list)

                self.images_list = result
                self.sort_type = 'reordered'

    def _find_image_by_hash_and_retrieve(self, hash_value, temp_list):
        for file_data in self.images_list:
            if compare_md5_strings(file_data.md5, hash_value):
                temp_list.append(file_data)
                self.images_list.remove(file_data)
                break

    modifiers_attrs = [
        'deep_scan',
    ]

    def get_phantomed_image_list(self):
        phantom_image = LibraryData().phantom_image
        return itertools.chain(self.images_list, [phantom_image])

    def get_phantomed_image_rows(self, count):
        rows = []
        images = self.images_list
        for i in range(0, len(images), count):
            row = images[i:i+count]
            row.append(LibraryData().phantom_image)
            rows.append(row)
        return rows

    def get_modifiers(self):
        modifiers = []
        for ma in self.modifiers_attrs:
            if getattr(self, ma, None):
                s = f'-{ma}'
                modifiers.append(s)
        return " ".join(modifiers)

    def set_modifiers(self, modifiers_string):
        # print('set_modifiers')
        for ma in self.modifiers_attrs:
            s = f'-{ma}'
            value = s in modifiers_string
            setattr(self, ma, value)
            to_print = f"{ma} is set to {value}"
            # print(to_print)

    def do_sort(self, sort_type, reversed=False):
        file_data = self.current_image()
        key_function = None
        if sort_type != "original":
            if sort_type == "filename":
                key_function = operator.attrgetter("filename")
            elif sort_type == "creation_date":
                key_function = operator.attrgetter("creation_date")
            self.images_list = list(sorted(
                self.images_list,
                key=key_function,
                reverse=reversed
            ))
        else:
            self.images_list = self.original_list[:]
        self._image_index = self.images_list.index(file_data)
        self.sort_type = sort_type
        self.sort_type_reversed = reversed

    def get_current_image_name(self):
        try:
            im = self.images_list[self._image_index]
            return os.path.basename(im.filepath)
        except:
            return ""

    def current_image(self):
        try:
            return self.images_list[self._image_index]
        except:
            return FileData("", None)

    def next_image(self):
        if self._image_index < len(self.images_list)-1:
            # self._image_index += 1
            self.set_current_index(self._image_index + 1)
        return self.current_image()

    def previous_image(self):
        if self._image_index > 0:
            # self._image_index -= 1
            self.set_current_index(self._image_index - 1)
        return self.current_image()

    def count(self):
        return len(self.images_list)

    def get_current_index(self):
        return self._image_index

    def set_current_index(self, index):
        self.before_index = self._image_index
        self._image_index = index
        # folder_data = self
        # mw = LibraryData.globals.main_window
        # mw.update_thumbnails_row_relative_offset(folder_data)

    def is_fav_folder(self):
        return LibraryData().fav_folder is self

    def is_tag_folder(self):
        return self.tag_data is not None

    def is_comments_folder(self):
        return LibraryData().comments_folder is self

    def get_current_thumbnail(self):
        if self.is_fav_folder():
            return LibraryData().globals.FAV_BIG_ICON
        elif self.is_tag_folder():
            return LibraryData().globals.TAG_BIG_ICON
        elif self.is_comments_folder():
            return LibraryData().globals.COMMENTS_BIG_ICON
        else:
            try:
                return self.images_list[self._image_index].get_thumbnail()
            except:
                path = os.path.join(os.path.dirname(__file__), "missing.jpg")
                ico = QIcon()
                ico.addPixmap(QPixmap(path))
                return ico.pixmap(QSize(50, 50))

    class PreviewsGrid():

        def __init__(self, number_of_columns, page):
            self.scroll_offset = 0
            self.number_of_columns = number_of_columns
            self.gap = 0
            self.column_width = 0
            self.filter = False
            self.page = page
            self.progressive_ongoing = False
            self.create_columns()
            self._images_data_in_layout = []

            self.set_column_width(LibraryData.globals.PREVIEW_WIDTH)

        def configure(self, MW):
            if self.page == MW.pages.WATERFALL_PAGE:
                self.set_vertical_gap(MW.waterfall_grid_get_vertical_spacing())
                # для waterfall никогда не показываем неподдерживаемые файлы отображаемые превьюшкой «?!»
                self.set_filter(True)

        @classmethod
        def get_columns_number(cls, page):
            MW = LibraryData().globals.main_window
            if page == MW.pages.WATERFALL_PAGE:

                SCROLLBAR_WIDTH = MW.SCROLLBAR_WIDTH
                # вычитаем место для скроллбаров, чтобы они всегда помещались
                waterfall_width = MW.rect().width() - SCROLLBAR_WIDTH*10
                calc_number = cls.calc_columns_number(waterfall_width, page)
                desired_number = int(MW.STNG.waterfall_columns_number)
                if desired_number == 0:
                    number = calc_number
                else:
                    number = min(desired_number, calc_number)
                return number

            elif page == MW.pages.LIBRARY_PAGE:

                library_width = MW.rect().width()
                library_width /= 2
                return cls.calc_columns_number(library_width, page)

        @classmethod
        def calc_columns_number(cls, columns_horizontal_space, page):
            MW = LibraryData().globals.main_window
            waterfall_page = (page == MW.pages.WATERFALL_PAGE)

            count = int(columns_horizontal_space/LibraryData.globals.PREVIEW_WIDTH)
            count = max(count, 1)
            if waterfall_page and count > 1:
                gap = MW.waterfall_grid_get_horizontal_spacing()
                # gap добавляется и к columns_horizontal_space, чтобы не возиться с лишними ветвлениями
                count = int((columns_horizontal_space+gap)/(LibraryData.globals.PREVIEW_WIDTH+gap))
                count = max(count, 1)
            return count

        def create_columns(self):
            class LibraryModeImageColumn():
                def __init__(self):
                    self.images_data = []
                    self.height = 0

                def add_image(self, file_data, gap_height):
                    if not self.images_data:
                        gap_height = 0
                    file_data._waterfall_preview_column_absolute_offset = int(self.height)
                    self.images_data.append(file_data)
                    self.height += file_data.preview_size.height() + gap_height

            self.columns = [LibraryModeImageColumn() for i in range(self.number_of_columns)]
            self.any_image = False

        def set_vertical_gap(self, gap):
            self.gap = gap

        def set_column_width(self, width):
            self.column_width = width

        def add_image(self, file_data, remember=True):
            if self.filter and file_data.preview_error:
                pass
            else:
                min_content_height_col = min(self.columns, key=lambda col: col.height)
                min_content_height_col.add_image(file_data, self.gap)
                if remember:
                    self._images_data_in_layout.append(file_data)
                self.any_image = True

        def set_filter(self, value):
            self.filter = value

        def finished(self):
            self._images_data_in_layout.clear()
            self.progressive_ongoing = False

        @classmethod
        def finish_grids(cls, folder_data):
            folder_data.waterfall_previews.finished()
            folder_data.library_previews.finished()
            MW = LibraryData().globals.main_window
            MW.waterfall_on_app_start_callback()

        @classmethod
        def start_grids(cls, folder_data):
            if folder_data:
                cls.set_empty_grids(folder_data)
                folder_data.waterfall_previews.progressive_ongoing = True
                folder_data.library_previews.progressive_ongoing = True

        @classmethod
        def set_empty_grids(cls, folder_data):
            pages = LibraryData().MainWindowClass.pages
            folder_data.waterfall_previews = cls(0, pages.WATERFALL_PAGE)
            folder_data.library_previews = cls(0, pages.LIBRARY_PAGE)

        @classmethod
        def step(cls, folder_data, file_data):
            folder_data.waterfall_previews.progressively_fill_layout(file_data)
            folder_data.library_previews.progressively_fill_layout(file_data)

        def progressively_fill_layout(self, file_data):
            """
                Этот метод рассчитывает столбцы ВО ВРЕМЯ ГЕНЕРАЦИИ ПРЕВЬЮШЕК,
                тем самым сетка с превьюшками заполняется во время генерации
            """
            MW = LibraryData().globals.main_window

            actualized_number_of_columns = self.get_columns_number(self.page)
            if self.number_of_columns != actualized_number_of_columns:
                # если кол-во столбцов устарело, то стосим старые столбцы,
                # делаем новые и в эти новые добавляем уже ранее добавленные превьюшки
                self.number_of_columns = actualized_number_of_columns
                for col in self.columns:
                    col.images_data.clear()
                self.configure(MW)
                self.create_columns()
                for imd in self._images_data_in_layout:
                    self.add_image(imd, remember=False)

            self.add_image(file_data)

        @classmethod
        def create_grid(cls, folder_data, page):
            """
                Этот метод класса рассчитывает столбцы, КОГДА ВСЕ ПРЕВЬЮШКИ СГЕНЕРИЛИСЬ,
                тем самым отрабатываются ситуации,
                когда размеры окна изменились или произошли другие события,
                которые могут повлиять на кол-во столбцов
            """

            # (30 янв 26) тут я хотел досрочно выходить из функции, если
            # number_of_columns = waterfall_number_of_columns или number_of_columns = library_number_of_columns,
            # но потом пришла мысль, что кол-во картинок может не изменится,
            # но при этом содержимое, то есть высота каждой превьюшки, - вполне может.
            # Так что no fancy crap, ok, оставляем всё как есть.
            MW = LibraryData().globals.main_window

            number_of_columns = cls.get_columns_number(page)
            pg = folder_data.PreviewsGrid(number_of_columns, page)
            pg.configure(MW)

            # according to make_thumbnails_and_previews
            pivot_image = folder_data.modified_order_pivot_index
            if pivot_image in folder_data.images_list:
                images_list = list(get_index_centered_list(folder_data.images_list, pivot_image))
            else:
                images_list = folder_data.images_list

            for n, file_data in enumerate(images_list):
                pg.add_image(file_data, remember=False)

            if page == MW.pages.WATERFALL_PAGE:
                folder_data.waterfall_previews = pg
            elif page == MW.pages.LIBRARY_PAGE:
                folder_data.library_previews = pg

class FileData():

    CURRENT_ID = 0
    @classmethod
    def set_id(cls, obj):
        obj.id = cls.CURRENT_ID
        cls.CURRENT_ID += 1

    def make_copy(self, linked=False):
        copied_fda = FileData(self.filepath, self.folder_data, make_copy=True)
        attributes = self.__dict__.items()
        exclude = ("id", "board_items", "folder_data")
        for attr_name, attr_value in attributes:
            if attr_name in exclude:
                continue
            at = type(attr_value)
            if at in [QPointF, QRectF]:
                attr_value = at(attr_value)
            setattr(copied_fda, attr_name, attr_value)
        if linked:
            copied_fda.folder_data = self.folder_data
            self.folder_data.images_list.append(copied_fda)
        else:
            copied_fda.folder_data = None
        return copied_fda

    def __init__(self, filepath, folder_data, make_copy=False):
        super().__init__()

        self.set_id(self)

        self.virtual = False

        self.scale = None
        self.position = None
        self.hint_position = None
        self.image_rotation = 0
        self.is_supported_filetype = True
        self.is_audio_video_filetype = False
        self.is_video_filetype = False
        self.thumbnail = None or LibraryData().globals.DEFAULT_THUMBNAIL
        self.folder_data = folder_data
        self.set_filepath(filepath)
        self.preview_size = QSize(0, 0)
        self.anim_paused = False
        self.svg_scale_factor = 2
        self.anim_cur_frame = 0

        self.preview_error = False

        self.source_width = 0
        self.source_height = 0

        self.preview_ui_rect = QRect()

        self._preview = None

        self._ui_control_panel_rect = None

        if not make_copy:
            self.is_supported_filetype = LibraryData.is_interest_file(self.filepath)
            self.is_audio_video_filetype, self.is_video_filetype = LibraryData.is_audio_video_file(self.filepath)

            if self.filepath and not LibraryData().globals.lite_mode:
                if LibraryData.is_interest_file(self.filepath):
                    self.md5, self.md5_tuple = generate_md5(self.filepath)
                else:
                    self.md5, self.md5_tuple = "", ()
                self.creation_date = self.get_creation_date()
                self.image_metadata = dict()
                self.disk_size = get_file_size(self.filepath)
            else:
                self.creation_date = 0
                self.md5, self.md5_tuple = "", ()
                self.image_metadata = dict()
                self.disk_size = 0

        self._waterfall_preview_column_absolute_offset = 0

        self.board_items = []

        # UI
        self._touched = False               # обнуляется после отпускания кнопки мыши
        self._selected = False              # обнуляется после каждого перемещения
        self._is_phantom = False

        self._is_animated_file = None
        self._is_animated_apng = None
        self._is_svg_file = None

        self.previews_grids_cached_original = None

    def set_filepath(self, filepath):
        self.filename = os.path.basename(filepath)
        if filepath:
            self.filepath = os.path.normpath(filepath)
        else:
            self.filepath = ""

    @property
    def is_svg_file(self):
        if self._is_svg_file is None:
            LD = LibraryData
            self._is_svg_file = LD.is_svg_file(self.filepath)
        return self._is_svg_file

    # для страниц Boards и Library
    @property
    def is_animated_file(self):
        if self._is_animated_file is None:
            LD = LibraryData
            self._is_animated_file = any((
                    LD.is_gif_file(self.filepath)
                ,   LD.is_webp_file_animated(self.filepath)
                ,   self.is_animated_apng
            ))
        return self._is_animated_file

    # для страниц Board, Library, Viewer
    @property
    def is_animated_apng(self):
        if self._is_animated_apng is None:
            LD = LibraryData
            # is_apng_file_animated читает файл для своей работы,
            # лучше закешировать результат её вызова и вызывать только раз,
            # и то, если данные потребовались, а не просто при создании экземпляра FileData
            self._is_animated_apng = LD.is_apng_file_animated(self.filepath)
        return self._is_animated_apng

    # атрибут preview нужен для boards, иначе будет вылет
    @property
    def preview(self):
        if self._preview is None:
            self._preview = generate_info_pixmap(_("No images\nin group"), "", size=1000, no_background=False)
            self.source_width = self.preview.width()
            self.source_height = self.preview.height()
        else:
            return self._preview
    @preview.setter
    def preview(self, value):
        self._preview = value
    @preview.deleter
    def preview(self):
        del self._preview

    def get_creation_date(self):
        path_to_file = self.filepath
        if platform.system() == 'Windows':
            return os.path.getctime(path_to_file)
        else:
            stat = os.stat(path_to_file)
            try:
                return stat.st_birthtime
            except AttributeError:
                # We're probably on Linux. No easy way to get creation dates here,
                # so we'll settle for when its content was last modified.
                return stat.st_mtime

    def store_ui_data(self):
        MW = LibraryData().globals.main_window
        self.scale = MW.image_scale
        self.position = MW.image_center_position - QPointF(MW.width()/2, MW.height()/2).toPoint()
        self.image_rotation = MW.image_rotation
        if MW.animated:
            self.anim_cur_frame = MW.movie.currentFrameNumber()

    def load_ui_data(self, cp=None):
        MW = LibraryData().globals.main_window
        if self.scale:
            MW.image_scale = self.scale
        if self.position or True:
            new_pos = (self.position or QPoint(0, 0)) + QPointF(MW.width()/2, MW.height()/2).toPoint()
            animation_needed = cp != new_pos
            if not animation_needed:
                pass
                # print("позиции центральной точки одинаковые, анимация не нужна")
            if cp and animation_needed:
                MW.block_paginating = True
                MW.animate_properties(
                    [(MW, "image_center_position", cp, new_pos, MW.update)],
                    duration=0.1,
                    callback_on_finish=lambda: setattr(MW, "block_paginating", False),
                    anim_id="paginating"
                )
            else:
                MW.image_center_position = new_pos
        if self.image_rotation:
            MW.image_rotation = self.image_rotation
        self.update_fav_button_state()
        if MW.animated and self.anim_paused:
            MW.movie.jumpToFrame(self.anim_cur_frame)
            MW.get_rotated_pixmap(force_update=True)

    def update_fav_button_state(self):
        if LibraryData().globals.lite_mode:
            return
        if not LibraryData().globals.main_window.is_viewer_page_active():
            return
        favorite_btn = LibraryData().globals.control_panel.favorite_btn
        if LibraryData().is_in_fav_list(self):
            favorite_btn.setText("-")
            favorite_btn.id = "favorite_added"
        else:
            favorite_btn.setText("+")
            favorite_btn.id = "favorite"

    def set_thumbnail(self, thumbnail):
        self.thumbnail = thumbnail

    def get_thumbnail(self):
        return self.thumbnail

    def __repr__(self):
        return f'IMAGE from {self.filename}'





class FinderWindow(QWidget):

    isWindowVisible = False
    is_initialized = False

    button_style = """QPushButton{
        font-size: 20px;
        color: #303940;
        text-align: center;
        border-radius: 5px;
        background: rgb(220, 220, 220);
        font-family: 'Consolas';
        font-weight: bold;
        border: 3px dashed #303940;
        padding: 5px;
        height: 40px;
    }
    QPushButton:hover{
        background-color: rgb(253, 203, 54);
        color: black;
    }
    QPushButton#red, QPushButton#green{
        color: rgb(210, 210, 210);
        background-color: none;
        border: none;
    }
    QPushButton#green{
        color: rgb(70, 200, 70);
    }
    QPushButton#red{
        color: rgb(220, 70, 70);
    }
    QPushButton#red:hover{
        color: rgb(200, 0, 0);
        background-color: rgba(220, 50, 50, 0.1);
    }
    QPushButton#green:hover{
        color: rgb(0, 220, 0);
        background-color: rgba(50, 220, 50, 0.1);
    }
    """

    def __new__(cls, *args, **kwargs):
        if not hasattr(cls, 'instance'):
            cls.instance = super(FinderWindow, cls).__new__(cls, *args, **kwargs)
        return cls.instance

    @classmethod
    def center_if_on_screen(cls):
        if hasattr(cls, "instance"):
            window = cls.instance
            if window.isVisible():
                cls.pos_at_center(window)

    def show(self, *args):
        super().show()

    @classmethod
    def pos_at_center(cls, self):

        MW = self.parent()
        cp = QDesktopWidget().availableGeometry().center()
        cp = MW.rect().center()
        qr = self.frameGeometry()
        qr.moveCenter(cp)
        self.move(qr.topLeft())
        self.activateWindow()

    def __init__(self, parent):
        if self.is_initialized:
            return

        super().__init__(parent)

        self.setWindowFlags(Qt.Dialog | Qt.WindowStaysOnTopHint | Qt.FramelessWindowHint)
        self.setWindowModality(Qt.WindowModal)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        self.resize(parent.rect().width()-200, parent.rect().height()-400)
        # show at center
        FinderWindow.pos_at_center(self)
        # ui init
        main_style = "font-size: 11pt; font-family: 'Consolas'; "
        style = main_style + " color: white; "
        editfieled_style = style + " background-color: transparent; border: none; "
        main_style_button = "font-size: 13pt; padding: 5px 0px;"

        main_layout = QVBoxLayout()
        main_layout.setAlignment(Qt.AlignTop)
        label = QLabel()
        label.setText(_("Find outdated records in database"))
        label.setFixedHeight(50)
        label.setAlignment(Qt.AlignCenter)
        label.setStyleSheet(style)
        main_layout.addWidget(label)

        self.first_label = QLabel()
        self.first_label.setStyleSheet(style)
        main_layout.addWidget(self.first_label)

        self.second_label = QLabel()
        self.second_label.setStyleSheet(style)
        main_layout.addWidget(self.second_label)

        self.output_field = QTextEdit()
        self.output_field.setStyleSheet(editfieled_style)
        # self.output_field.setText("\n"*10)

        self.records_comments = []
        self.records_favs = []
        self.records_tags = []


        scroll_bars_style = """
            QScrollBar {
                border-radius: 5px;
                background: rgb(40, 50, 60);
            }
            QScrollBar:vertical {
                width: 10px;
                border-radius: 5px;
            }
            QScrollBar::handle {
                background: rgb(210, 210, 210);
                border-radius: 5px;
            }
            QScrollBar::handle:vertical {
                width: 10px;
                min-height: 10px;
                border-radius: 5px;
            }
            QScrollBar::add-line:vertical {
                 background: transparent;
            }
            QScrollBar::sub-line:vertical {
                 background: transparent;
            }
            QScrollBar::up-arrow:vertical, QScrollBar::down-arrow:vertical {
                 background: transparent;
            }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
                 background: transparent;
            }

            QScrollArea:vertical {
                height: 15px;
                background-color: transparent;
                border: none;
            }

            QTextEdit{
                color: white;
                background-color: transparent;
                border: none;
            }

            """


        self.output_field.setStyleSheet(scroll_bars_style)
        main_layout.addWidget(self.output_field)

        green_button = QPushButton(_("Define outdate database records"))
        green_button.clicked.connect(self.green_button_handler)
        green_button.setStyleSheet(main_style_button)

        search_button = QPushButton(_("Try to fix outdated records"))
        search_button.clicked.connect(self.search_button_handler)
        search_button.setStyleSheet(main_style_button)

        red_button = QPushButton(_("Close"))
        red_button.clicked.connect(self.red_button_handler)
        red_button.setStyleSheet(main_style_button)
        red_button.setCursor(Qt.PointingHandCursor)

        green_button.setStyleSheet(self.button_style)
        green_button.setObjectName("green")
        green_button.setCursor(Qt.PointingHandCursor)

        search_button.setStyleSheet(self.button_style)
        search_button.setObjectName("green")
        search_button.setCursor(Qt.PointingHandCursor)

        red_button.setStyleSheet(self.button_style)
        red_button.setObjectName("red")

        buttons = QHBoxLayout()
        buttons.addWidget(green_button)
        buttons.addWidget(search_button)
        buttons.addWidget(red_button)
        # main_layout.addSpacing(0)
        main_layout.addLayout(buttons)
        self.setLayout(main_layout)
        # self.setParent(parent)

        FinderWindow.isWindowVisible = True
        self.is_initialized = True

    def search_button_handler(self):
        self.search_records()

    def red_button_handler(self):
        self.hide()

    def green_button_handler(self):
        self.find_lost_records()

    def search_records(self):
        records = []
        records.extend(self.records_comments)
        records.extend(self.records_favs)
        records.extend(self.records_tags)

        if not records:
            self.to_output(_("No outdated records detected!"))
            return

        search_paths = []

        def scan_folder(folder_path, filepath, md5_str, disk_size, deep=False):
            filepath = filepath.lower()
            _, ext = os.path.splitext(filepath)
            for cur_dir, dirs, files in os.walk(folder_path):
                for filename in files:
                    cur_filepath = os.path.join(cur_dir, filename).lower()
                    _, cur_ext = os.path.splitext(cur_filepath)
                    cur_disk_size = get_file_size(cur_filepath)
                    if disk_size == cur_disk_size:
                        if compare_md5_strings(md5_str, generate_md5(cur_filepath)[0]):
                            return cur_filepath
                if not deep:
                    break
            return None

        def search_record(filepath, md5_str, disk_size, search_paths):
            found = False
            # сначала пытаемся найти в исходной папке, если она существует
            dirpath = os.path.dirname(filepath)
            if os.path.exists(dirpath):
                found_path = scan_folder(dirpath, filepath, md5_str, disk_size)
                if found_path is not None:
                    return found_path

            for path in search_paths:
                found_path = scan_folder(dirpath, filepath, md5_str, disk_size, deep=True)
                if found_path is not None:
                    return found_path

            return None

        self.to_output("")

        fav_folder = LibraryData().get_fav_virtual_folder()
        comms_folder = LibraryData().get_comm_virutal_folder()

        def add_image_to_folder(image_path, folder_data):
            LibraryData().add_image_to_folderdata(image_path, folder_data)


        tag_records_updated_count = 0

        for record in records:
            self.to_output(' '.join(map(str, record)))
            md5_str, disk_size, filepath, r_type = record
            found_path = search_record(filepath, md5_str, int(disk_size), search_paths)
            if found_path is not None:
                if r_type == 'fav':
                    add_image_to_folder(found_path, fav_folder)
                elif r_type == 'comment':
                    LibraryData().restore_comment_record(found_path, filepath, md5_str, disk_size)
                    already_exists = False
                    for file_data in comms_folder.images_list:
                        if md5_str == file_data.md5:
                            already_exists = True
                            break
                    if not already_exists:
                        add_image_to_folder(found_path, comms_folder)
                elif r_type == 'tag':
                    tag_records_updated_count += 1
                    tag = LibraryData().restore_tag_record(found_path, filepath, md5_str, disk_size)
                    if tag is not None:
                        for folder_data in LibraryData().folders:
                            if folder_data.is_tag_folder() and folder_data.tag_data == tag:
                                add_image_to_folder(found_path, folder_data)
                                LibraryData().make_thumbnails_and_previews(folder_data, None)
                                LibraryData().store_tag_to_disk(tag)
                                break

            self.to_output(f'{found_path}')

        self.to_output(f'\n')

        if self.records_comments:
            LibraryData().make_thumbnails_and_previews(comms_folder, None)
            LibraryData().store_comments_list()
            self.to_output(_('Comments database updated!'))

        if self.records_favs:
            LibraryData().make_thumbnails_and_previews(fav_folder, None)
            LibraryData().store_fav_list()
            self.to_output(_('Favorites database updated!'))

        if self.records_tags and tag_records_updated_count > 0:
            self.to_output(_('Tags database updated!'))

        self.to_output(_('\nScanning is finished.'))

    def find_lost_records(self):
        self.records_comments = LibraryData().retrieve_lost_records_in_comments()
        if self.records_comments:
            self.to_output(_("Outdated records in comments database ({0}):").format(len(self.records_comments)))
        for record in self.records_comments:
            self.to_output(' '.join(map(str, record)))

        self.to_output("")

        self.records_favs = LibraryData().retrieve_lost_records_in_favs()
        if self.records_favs:
            self.to_output(_("Outdated records in favorites database ({0}):").format(len(self.records_favs)))
        for record in self.records_favs:
            self.to_output(' '.join(map(str, record)))

        self.to_output("")

        self.records_tags = LibraryData().retrieve_lost_records_in_tags()
        if self.records_tags:
            self.to_output(_("Outdated records in tags database ({0}):").format(len(self.records_tags)))
        for record in self.records_tags:
            self.to_output(' '.join(map(str, record)))
        # self.hide()

    def to_output(self, text):
        prev_cursor = self.output_field.textCursor()
        self.output_field.moveCursor(QTextCursor.End)
        self.output_field.insertPlainText(f'{text}\n')
        self.output_field.setTextCursor(prev_cursor)

    def hide(self):
        FinderWindow.isWindowVisible = False
        super().hide()

    def paintEvent(self, event):
        painter = QPainter()
        painter.begin(self)
        painter.setOpacity(0.9)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QBrush(Qt.black))
        painter.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 10, 10)
        painter.drawPath(path)
        painter.end()


    def mousePressEvent(self, event):
        pass
    def mouseMoveEvent(self, event):
        pass
    def mouseReleaseEvent(self, event):
        pass


    def keyReleaseEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.red_button_handler()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.red_button_handler()


# для запуска программы прямо из этого файла при разработке и отладке
if __name__ == '__main__':
    import subprocess
    subprocess.Popen([sys.executable, "-u", "_viewer.pyw"])
    sys.exit()
