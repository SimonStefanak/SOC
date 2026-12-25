/* Book page: shelf status, dates, rating stars and heart.
   Every change on the book card is saved in the background (POST with
   X-Requested-With, answered with JSON by books.views.book).
   The review text is only saved by the "Save review" button, which also saves in the background. */
(function () {
  "use strict";

  var form = document.getElementById("book-form");
  if (!form) return; // logged out: nothing to save

  var statusInput = document.getElementById("status");
  var statusButtons = Array.prototype.slice.call(document.querySelectorAll(".shelf__status button"));
  var ratingInput = document.getElementById("rating-input");
  var favoriteInput = document.getElementById("favorite-input");
  var likeBtn = document.getElementById("like-btn");
  var stars = Array.prototype.slice.call(document.querySelectorAll(".rate__star"));
  var dates = document.getElementById("dates");
  var datesLabel = document.getElementById("dates-label");
  var started = document.getElementById("started");
  var finished = document.getElementById("finished");
  var msg = document.getElementById("shelf-msg");
  var msgTimer;

  /* ---------- saving ---------- */

  function showMessage(text, isError) {
    clearTimeout(msgTimer);
    msg.textContent = text;
    msg.classList.toggle("is-error", !!isError);
    msg.classList.add("is-shown");    // fades in (motion.css)
    if (!isError) msgTimer = setTimeout(function () { msg.classList.remove("is-shown"); }, 1600);
  }

  // Replay a one-off animation class (motion.css), optionally after a delay
  function pop(el, delay) {
    delay = delay || 0;
    clearTimeout(el._popTimer);
    el.classList.remove("is-pop");
    void el.offsetWidth;              // restart the animation if it's already running
    el.querySelector("svg").style.animationDelay = delay + "ms";
    el.classList.add("is-pop");
    el._popTimer = setTimeout(function () { el.classList.remove("is-pop"); }, delay + 700);
  }

  function setStatus(value) {
    statusInput.value = value;
    statusButtons.forEach(function (b) {
      b.setAttribute("aria-pressed", String(b.dataset.status === value));
    });
  }

  function save() {
    var data = new FormData(form);   // includes the card controls via form="book-form"
    data.delete("review_text");       // the review is saved with its own button
    fetch(form.action, {
      method: "POST",
      body: data,
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin"
    })
      .then(function (res) { return res.json(); })
      .then(function (json) {
        if (json.ok) {
          setStatus(json.status);   // the server may pick a shelf for you
          showMessage("✓ Saved");
        } else {
          showMessage(json.errors.join(" "), true);
        }
      })
      .catch(function () { showMessage("Couldn't save. Check your connection.", true); });
  }

  /* ---------- shelf status ---------- */

  // one of three can be on; clicking the one that's on takes the book off the shelf
  statusButtons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      var wasOn = btn.getAttribute("aria-pressed") === "true";
      setStatus(wasOn ? "" : btn.dataset.status);
      if (!wasOn) pop(btn);
      save();
    });
  });

  /* ---------- dates: Started -> Finished -> "Started – Finished" ---------- */

  function formatDate(value) {
    if (!value) return "dd/mm/yyyy";
    var p = value.split("-");          // yyyy-mm-dd
    return p[2] + "/" + p[1] + "/" + p[0];
  }

  function renderDates() {
    [started, finished].forEach(function (input) {
      var text = input.parentNode.querySelector(".dates__text");
      text.textContent = formatDate(input.value);
      text.classList.toggle("is-empty", !input.value);
    });
    var step = finished.value ? "done" : started.value ? "finish" : "start";
    dates.dataset.step = step;
    datesLabel.textContent = step === "done" ? "Started – Finished" : step === "finish" ? "Finished" : "Started";
  }

  [started, finished].forEach(function (input) {
    // open the calendar when the field is clicked (the input itself is invisible)
    input.addEventListener("click", function () {
      if (input.showPicker) { try { input.showPicker(); } catch (e) { /* not allowed: browser default */ } }
    });
    input.addEventListener("change", function () {
      renderDates();
      save();
    });
  });

  /* ---------- pages in your copy ---------- */

  var pages = document.getElementById("pages");
  if (pages) {
    pages.addEventListener("change", save);
    // Enter would submit the review form (and reload the page); save the number instead
    pages.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); pages.blur(); }
    });
  }

  /* ---------- rating stars ---------- */


  /* Half stars: the left half of a star means x.5, the right half a whole star.
     Keyboard: Enter/Space on a star gives the whole star, arrow keys move by half. */
  function starValue(star, event) {
    var value = Number(star.dataset.value);
    // a keyboard "click" (Enter/Space) has no pointer position: whole star
    var fromKeyboard = event && event.type === "click" && event.detail === 0;
    if (event && !fromKeyboard && typeof event.clientX === "number") {
      var box = star.getBoundingClientRect();
      if (event.clientX - box.left < box.width / 2) value -= 0.5;
    }
    return value;
  }
  function paintStars(upTo) {
    stars.forEach(function (s) {
      var v = Number(s.dataset.value);
      s.classList.toggle("is-on", v <= upTo);
      s.classList.toggle("is-half", v - 0.5 === upTo);
    });
  }

  function currentRating() { return Number(ratingInput.value) || 0; }

  function setRating(next) {
    ratingInput.value = next || "";
    stars.forEach(function (s) { s.setAttribute("aria-pressed", String(Number(s.dataset.value) === next)); });
    paintStars(next);
    // a little wave across the stars you just lit
    stars.forEach(function (s, i) { if (i < Math.ceil(next)) pop(s, i * 45); });
    save();
  }

  stars.forEach(function (star) {
    star.addEventListener("mousemove", function (e) { paintStars(starValue(star, e)); });
    star.addEventListener("mouseleave", function () { paintStars(currentRating()); });
    star.addEventListener("click", function (e) {
      var value = starValue(star, e);
      setRating(currentRating() === value ? 0 : value);   // the same value again clears it
    });
    star.addEventListener("keydown", function (e) {
      if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
      e.preventDefault();
      var step = e.key === "ArrowRight" ? 0.5 : -0.5;
      setRating(Math.min(5, Math.max(0, currentRating() + step)));
    });
  });

  /* ---------- heart ---------- */

  likeBtn.addEventListener("click", function () {
    var on = likeBtn.getAttribute("aria-pressed") !== "true";
    likeBtn.setAttribute("aria-pressed", String(on));
    favoriteInput.value = on ? "true" : "false";
    pop(likeBtn);
    save();
  });

  /* ---------- review: saved without a reload, then it slides over to the list ---------- */

  var review = document.getElementById("review");
  var editInput = document.getElementById("review-edit");
  var reviewLabel = form.querySelector('label[for="review"]');
  var reviewMsg = document.getElementById("review-msg");
  var cancelBtn = document.getElementById("review-cancel");
  var sending = false;

  // text in the box: `editing` changes the shown review, otherwise saving adds a new one
  function fillBox(text, editing) {
    review.value = text;
    editInput.value = editing ? "1" : "";
    cancelBtn.hidden = !editing;
    reviewLabel.textContent = editing ? "Edit your review"
      : document.querySelector("#review-list .review--own") ? "Write another review" : "Your review";
    review.dispatchEvent(new Event("input"));     // the character count follows (site.js)
  }

  document.addEventListener("click", function (e) {
    var edit = e.target.closest("[data-review-edit]");
    if (!edit) return;
    e.preventDefault();
    reviewMsg.textContent = "";
    fillBox(edit.dataset.text, true);
    review.focus();
  });
  cancelBtn.addEventListener("click", function (e) {
    e.preventDefault();
    fillBox("", false);
  });

  /* Swap in the new list and animate from where things were: your review starts over the
     text box and slides to the top of the list, the one it replaces fades out under it,
     and the others glide down to make room. */
  function showReviews(html) {
    var box = review.getBoundingClientRect();
    var list = document.getElementById("review-list");
    var before = {};
    list.querySelectorAll(".review[id]").forEach(function (li) { before[li.id] = li.getBoundingClientRect().top; });
    var replaced = list.querySelector(".review--own");

    var holder = document.createElement("div");
    holder.innerHTML = html;
    var fresh = holder.querySelector("#review-list");
    fresh.classList.add("is-live");               // no entrance animation (motion.css)
    list.replaceWith(fresh);

    var mine = fresh.querySelector(".review--own");
    if (!mine || !mine.animate || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var ease = "cubic-bezier(0.22, 1, 0.36, 1)";
    fresh.querySelectorAll(".review[id]").forEach(function (li) {
      var moved = before[li.id] - li.getBoundingClientRect().top;
      if (li !== mine && moved) {
        li.animate([{ transform: "translateY(" + moved + "px)" }, { transform: "none" }], { duration: 500, easing: ease });
      }
    });
    if (replaced) {
      replaced.removeAttribute("id");
      replaced.classList.add("review--leaving");
      replaced.inert = true;
      fresh.appendChild(replaced);
      replaced.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 350, fill: "forwards" }).onfinish = function () { replaced.remove(); };
    }
    var end = mine.getBoundingClientRect();
    mine.classList.add("is-sliding");             // above the other bubbles
    mine.animate([
      { transform: "translate(" + (box.left - end.left) + "px, " + (box.top - end.top) + "px)", opacity: 0.3 },
      { opacity: 1, offset: 0.3 },
      { transform: "none", opacity: 1 }
    ], { duration: 750, easing: ease }).onfinish = function () { mine.classList.remove("is-sliding"); };
    // on a phone the list is under the form: make sure you see it land
    mine.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (sending) return;
    if (!review.value.trim()) {
      reviewMsg.textContent = "Write something first.";
      review.focus();
      return;
    }
    sending = true;
    reviewMsg.textContent = "";
    fetch(form.action, {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Requested-With": "XMLHttpRequest" },
      credentials: "same-origin"
    })
      .then(function (res) { return res.json(); })
      .then(function (json) {
        if (!json.ok) { reviewMsg.textContent = json.errors.join(" "); return; }
        setStatus(json.status);
        showReviews(json.html);
        fillBox("", false);
        reviewMsg.textContent = "Review saved.";
      })
      .catch(function () { reviewMsg.textContent = "Couldn't save. Check your connection."; })
      .then(function () { sending = false; });
  });
})();

/* Review bubbles. The listeners are on the document, so they also work on bubbles
   that are put in later (after saving a review). */
(function () {
  "use strict";

  // a click anywhere on a bubble opens or closes that reader's earlier reviews
  document.addEventListener("click", function (e) {
    var bubble = e.target.closest(".review--more");
    if (!bubble || e.target.closest("a, button, form, details")) return;
    if (String(window.getSelection())) return;    // selecting text is not a click
    var past = bubble.querySelector(".review__past");
    past.open = !past.open;
  });

  document.addEventListener("submit", function (e) {
    if (e.target.matches("[data-review-delete]") && !window.confirm("Delete this review?")) e.preventDefault();
  });

  /* The heart under other readers' reviews (views.like_review). It changes at once and goes
     back if saving fails. */
  var busy = new WeakSet();

  function label(n) { return n + " like" + (n === 1 ? "" : "s"); }

  document.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches("form.review__like")) return;
    e.preventDefault();
    if (busy.has(form)) return;
    busy.add(form);
    var button = form.querySelector(".like");
    var count = form.querySelector(".review__likes");
    function show(liked, text) {
      button.setAttribute("aria-pressed", String(liked));
      button.value = liked ? "false" : "true";      // what the next click asks for
      count.textContent = text;
    }
    var liked = button.getAttribute("aria-pressed") !== "true";
    var before = parseInt(count.textContent, 10) || 0;
    var data = new FormData(form);
    data.set("on", String(liked));
    show(liked, label(Math.max(0, before + (liked ? 1 : -1))));
    button.classList.remove("is-pop");
    void button.offsetWidth;                      // restart the little pop (motion.css)
    button.classList.add("is-pop");
    fetch(form.action, { method: "POST", body: data, credentials: "same-origin",
                         headers: { "X-Requested-With": "XMLHttpRequest" } })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (json) { show(json.liked, label(json.likes)); })
      .catch(function () { show(!liked, label(before) + " · couldn't save, try again"); })
      .then(function () { busy.delete(form); });
  });
})();
