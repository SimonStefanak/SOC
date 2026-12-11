/* Book page: shelf status, dates, rating stars and heart.
   Every change on the book card is saved in the background (POST with
   X-Requested-With, answered with JSON by books.views.book).
   The review text is only saved by the "Save review" button. */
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

  /* ---------- review: grey bubble while it matches what's saved ---------- */

  var review = document.getElementById("review");
  var savedReview = review.value;
  var newReviewBtn = form.querySelector("[data-review-new]");

  // an unsaved edit goes back to the light box, so you can see it still needs saving
  review.addEventListener("input", function () {
    review.classList.toggle("is-saved", savedReview.trim() !== "" && review.value === savedReview);
  });

  // "New review" empties the box; saving then replaces the old review
  if (newReviewBtn) {
    newReviewBtn.addEventListener("click", function () {
      review.value = "";
      review.classList.remove("is-saved");
      review.focus();
    });
  }
})();
