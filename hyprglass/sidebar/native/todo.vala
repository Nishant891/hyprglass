namespace SwayNotificationCenter.Widgets {
    public class Todo : BaseWidget {
        public override string widget_name { get { return "todo"; } }

        Gtk.Box tasks;
        Gtk.Entry entry;
        Gtk.Label status;
        Gtk.Label empty;
        Gee.ArrayList<TaskRow> rows = new Gee.ArrayList<TaskRow> ();
        bool busy = false;
        uint refresh_timer = 0;
        string last_snapshot = "";

        public Todo (string suffix) {
            base (suffix);
            orientation = Gtk.Orientation.VERTICAL;
            spacing = 8;
            vexpand = true;

            var header = new Gtk.Box (Gtk.Orientation.HORIZONTAL, 8);
            var add = new Gtk.Button.with_label ("+");
            add.set_tooltip_text ("Add a task to today's note");
            add.add_css_class ("todo-add");
            add.clicked.connect (() => command.begin ({ "ensure" }));
            var title = new Gtk.Label ("Todo");
            title.add_css_class ("todo-title");
            title.xalign = 0;
            title.hexpand = true;
            header.append (title);
            header.append (add);
            append (header);

            tasks = new Gtk.Box (Gtk.Orientation.VERTICAL, 4);
            empty = new Gtk.Label ("No tasks today");
            empty.xalign = 0;
            empty.add_css_class ("todo-empty");
            tasks.append (empty);
            var scroller = new Gtk.ScrolledWindow ();
            scroller.set_policy (Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC);
            scroller.add_css_class ("todo-scroll");
            scroller.set_min_content_height (120);
            scroller.vexpand = true;
            scroller.set_child (tasks);
            append (scroller);

            entry = new Gtk.Entry ();
            entry.placeholder_text = "Add a task…";
            entry.visible = false;
            entry.activate.connect (() => {
                string text = entry.text.strip ();
                if (text.length > 0) command.begin ({ "add", text });
            });
            append (entry);

            status = new Gtk.Label ("");
            status.wrap = true;
            status.xalign = 0;
            status.visible = false;
            status.add_css_class ("todo-error");
            append (status);

            map.connect (() => {
                command.begin ({ "list" });
                if (refresh_timer == 0) {
                    refresh_timer = Timeout.add_seconds (30, () => {
                        command.begin ({ "list" });
                        return Source.CONTINUE;
                    });
                }
            });
            unmap.connect (() => {
                if (refresh_timer != 0) {
                    Source.remove (refresh_timer);
                    refresh_timer = 0;
                }
            });
        }

        async void command (owned string[] arguments, TaskRow? row = null) {
            if (busy) return;
            busy = true;
            try {
                string helper = Environment.get_variable ("HYPR_GLASS_COMMAND")
                    ?? Path.build_filename (Environment.get_home_dir (), ".config", "hypr", "bin", "hypr-glass");
                string[] argv = { helper, "notes" };
                foreach (string argument in arguments) argv += argument;
                var process = new Subprocess.newv (argv,
                    SubprocessFlags.STDOUT_PIPE | SubprocessFlags.STDERR_PIPE);
                string output;
                string errors;
                yield process.communicate_utf8_async (null, null, out output, out errors);
                var parser = new Json.Parser ();
                parser.load_from_data (output);
                var snapshot = parser.get_root ().get_object ();
                if (!process.get_successful ()) {
                    throw new IOError.FAILED (snapshot.get_string_member_with_default ("error", "Could not update today's note."));
                }
                if (last_snapshot != output) {
                    if (arguments[0] == "delete" && row != null) {
                        rows.remove (row);
                        tasks.remove (row);
                    }
                    render (snapshot.get_array_member ("tasks"));
                    last_snapshot = output;
                }
                status.visible = false;
                if (arguments[0] == "ensure") {
                    entry.visible = true;
                    entry.grab_focus ();
                }
                if (arguments[0] == "add") entry.text = "";
            } catch (Error error) {
                if (arguments[0] == "toggle" && row != null) row.restore ();
                status.label = error.message;
                status.visible = true;
            }
            busy = false;
        }

        void render (Json.Array snapshot) {
            var existing = new Gee.HashMap<string, Gee.ArrayList<TaskRow>> ();
            foreach (var row in rows) {
                var matches = existing[row.text];
                if (matches == null) {
                    matches = new Gee.ArrayList<TaskRow> ();
                    existing[row.text] = matches;
                }
                matches.add (row);
            }
            rows.clear ();
            Gtk.Widget previous = empty;
            foreach (unowned Json.Node node in snapshot.get_elements ()) {
                var task = node.get_object ();
                string text = task.get_string_member ("text");
                var matches = existing[text];
                TaskRow row;
                if (matches != null && !matches.is_empty) {
                    row = matches.remove_at (0);
                    if (row.get_prev_sibling () != previous)
                        tasks.reorder_child_after (row, previous);
                } else {
                    row = new TaskRow (text);
                    weak TaskRow target = row;
                    row.toggled.connect ((active) => {
                        if (busy) target.restore ();
                        else command.begin ({ "toggle", target.line, target.fingerprint, active.to_string () }, target);
                    });
                    row.delete_requested.connect (() => command.begin ({ "delete", target.line, target.fingerprint }, target));
                    tasks.insert_child_after (row, previous);
                }
                row.update (task);
                rows.add (row);
                previous = row;
            }
            foreach (var matches in existing.values)
                foreach (var row in matches) tasks.remove (row);
            empty.visible = rows.is_empty;
        }
    }

    private class TaskRow : Gtk.Box {
        public signal void toggled (bool active);
        public signal void delete_requested ();
        public string text { get; private set; }
        public string line { get; private set; }
        public string fingerprint { get; private set; }
        Gtk.CheckButton check;
        bool done;
        bool updating;

        public TaskRow (string text) {
            Object (orientation: Gtk.Orientation.HORIZONTAL, spacing: 6);
            this.text = text;
            check = new Gtk.CheckButton ();
            check.hexpand = true;
            var label = new Gtk.Label (text);
            label.wrap = true;
            label.wrap_mode = Pango.WrapMode.WORD_CHAR;
            label.xalign = 0;
            label.hexpand = true;
            check.set_child (label);
            check.toggled.connect (() => {
                if (!updating) toggled (check.active);
            });
            append (check);

            var remove = new Gtk.Button.from_icon_name ("edit-delete-symbolic");
            string delete_label = "Delete task: " + text;
            remove.set_tooltip_text (delete_label);
            remove.update_property (Gtk.AccessibleProperty.LABEL, delete_label, -1);
            remove.add_css_class ("todo-delete");
            remove.valign = Gtk.Align.CENTER;
            remove.clicked.connect (() => delete_requested ());
            append (remove);
        }

        public void update (Json.Object task) {
            line = task.get_int_member ("line").to_string ();
            fingerprint = task.get_string_member ("fingerprint");
            done = task.get_boolean_member ("done");
            restore ();
        }

        public void restore () {
            updating = true;
            check.active = done;
            updating = false;
        }
    }
}
