/* The list builder (mylists/edit.html): search for a book, click it to add it to the list,
   x to remove it. Each row carries a hidden "books" field, so the form's own Save sends the
   list; nothing is saved before that. It uses the same suggestions as the search page.
   "Or add from your lists" opens one of the reader's shelves or lists (list_source) to pick from. */
(function () {
  "use strict";
  var form = document.getElementById("list-builder");
  if (!form) return;
  var input = document.getElementById("list-search");
  var box = document.getElementById("list-suggest");
  var rows = document.getElementById("list-books");
  var count = document.getElementById("list-count");
  var url = form.dataset.suggestUrl;
  var max = Number(form.dataset.max);
  var source = document.getElementById("list-source");     // missing when every list is empty
  var picker = document.getElementById("list-picker");
  var pickerBooks = document.getElementById("picker-books");
  var pickerCount = document.getElementById("picker-count");
  var allButton = document.getElementById("picker-all");
  var timer = null, request = null, options = [], active = -1;
  var picked = [], sourceRequest = null;                    // the books of the opened list

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;     // text only: titles can never inject HTML
    return node;
  }
  function rowOf(id) { return rows.querySelector('[data-id="' + id + '"]'); }
  // "+ Add" / "Added" next to every book on offer, in the suggestions and in the picker
  function syncLabels() {
    form.querySelectorAll(".builder__added").forEach(function (label) {
      label.textContent = rowOf(label.dataset.for) ? "Added" : "+ Add";
    });
    if (allButton) allButton.disabled = picked.every(function (book) { return rowOf(book.id); });
  }
  function addLabel(node, book) {
    var label = el("span", "builder__added");
    label.dataset.for = book.id;
    node.appendChild(label);
  }
  function showCount(note) {
    var n = rows.children.length;
    count.textContent = note || (n ? n + " book" + (n === 1 ? "" : "s") + " on this list" : "No books yet. Search above to add some.");
  }
  function open(isOpen) {
    box.hidden = !isOpen;
    input.setAttribute("aria-expanded", String(isOpen));
    if (!isOpen) setActive(-1);
  }
  function setActive(index) {
    options.forEach(function (o, i) {
      o.classList.toggle("is-active", i === index);
      o.setAttribute("aria-selected", String(i === index));
    });
    active = index;
    if (index >= 0) {
      input.setAttribute("aria-activedescendant", options[index].id);
      options[index].scrollIntoView({ block: "nearest" });
    } else input.removeAttribute("aria-activedescendant");
  }

  // cover + title + author: the same in the suggestions and in the list
  function fill(node, book) {
    var cover = el("span", "suggest__cover");
    if (book.cover) { var img = el("img"); img.src = book.cover; img.alt = ""; cover.appendChild(img); }
    var text = el("span", "suggest__text");
    text.appendChild(el("span", "suggest__title", book.title));
    text.appendChild(el("span", "suggest__meta", book.author));
    node.appendChild(cover);
    node.appendChild(text);
  }

  // adds the row only; whoever calls it then refreshes the labels (once, also for "Add all")
  function addRow(book) {
    if (rowOf(book.id)) return;
    if (rows.children.length >= max) { showCount("A list can have up to " + max + " books."); return; }
    var li = el("li", "builder__row");
    li.dataset.id = book.id;
    var hidden = el("input");
    hidden.type = "hidden"; hidden.name = "books"; hidden.value = book.id;
    li.appendChild(hidden);
    fill(li, book);
    var x = el("button", "builder__remove");
    x.type = "button";
    x.setAttribute("aria-label", "Remove " + book.title);
    x.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
    li.appendChild(x);
    rows.appendChild(li);
    showCount();
  }
  function add(book) { addRow(book); syncLabels(); }

  function render(books) {
    box.textContent = "";
    options = [];
    if (!books.length) box.appendChild(el("p", "suggest__fix", "No books match that."));
    books.forEach(function (book, i) {
      var option = el("div", "suggest__item");
      option.id = "list-option-" + i;
      option.setAttribute("role", "option");
      fill(option, book);
      addLabel(option, book);
      option.addEventListener("click", function () { add(book); input.focus(); });
      options.push(option);
      box.appendChild(option);
    });
    syncLabels();
    open(true);
  }

  function search() {
    var query = input.value.trim();
    if (request) request.abort();
    if (query.length < 2) { options = []; open(false); return; }
    request = new AbortController();
    fetch(url + "?q=" + encodeURIComponent(query), { signal: request.signal, headers: { "Accept": "application/json" } })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data && input.value.trim() === query) render(data.books); })
      .catch(function () {});   // aborted by a newer keystroke, or offline
  }

  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(search, 150); });
  input.addEventListener("focus", function () { if (box.hidden && options.length) open(true); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Enter") {                       // adds the book, never sends the form
      e.preventDefault();
      if (!box.hidden && options.length) options[Math.max(active, 0)].click();
    } else if (box.hidden || !options.length) return;
    else if (e.key === "ArrowDown") { setActive((active + 1) % options.length); e.preventDefault(); }
    else if (e.key === "ArrowUp") { setActive(active <= 0 ? options.length - 1 : active - 1); e.preventDefault(); }
    else if (e.key === "Escape") { open(false); e.preventDefault(); }
  });
  document.addEventListener("pointerdown", function (e) { if (!e.target.closest(".builder__search")) open(false); });
  input.addEventListener("blur", function () { setTimeout(function () { if (document.activeElement !== input) open(false); }, 150); });
  box.addEventListener("pointerdown", function (e) { e.preventDefault(); });   // keep the cursor in the search box

  rows.addEventListener("click", function (e) {
    var x = e.target.closest(".builder__remove");
    if (x) { x.closest("li").remove(); showCount(); syncLabels(); input.focus(); options = []; open(false); }
  });

  if (source) {
    source.addEventListener("change", function () {
      if (sourceRequest) sourceRequest.abort();
      picked = [];
      pickerBooks.textContent = "";
      picker.hidden = !source.value;
      if (!source.value) return;
      pickerCount.textContent = "Loading…";
      allButton.hidden = true;
      sourceRequest = new AbortController();
      fetch(source.dataset.url + "?from=" + encodeURIComponent(source.value),
            { signal: sourceRequest.signal, headers: { "Accept": "application/json" } })
        .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
        .then(function (data) {
          picked = data.books;
          pickerCount.textContent = picked.length + " book" + (picked.length === 1 ? "" : "s");
          allButton.hidden = !picked.length;
          picked.forEach(function (book) {
            var li = el("li"), button = el("button", "suggest__item");
            button.type = "button";
            fill(button, book);
            addLabel(button, book);
            button.addEventListener("click", function () { add(book); });
            li.appendChild(button);
            pickerBooks.appendChild(li);
          });
          syncLabels();
        })
        .catch(function (error) {
          if (error.name !== "AbortError") pickerCount.textContent = "That list couldn't be loaded. Try again.";
        });
    });
    allButton.addEventListener("click", function () { picked.forEach(addRow); syncLabels(); });
  }

  var del = document.getElementById("delete-list");
  if (del) del.addEventListener("submit", function (e) { if (!window.confirm(del.dataset.confirm)) e.preventDefault(); });
  showCount();
})();
