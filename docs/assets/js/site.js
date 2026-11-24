/* Wolfe Design Build: mobile menu, homes chooser, homes filters, photo viewer, contact form. */
(function () {
  'use strict';

  function all(root, selector) {
    return Array.prototype.slice.call(root.querySelectorAll(selector));
  }

  /* Mobile menu */
  var toggle = document.querySelector('.nav-toggle');
  var nav = document.getElementById('site-nav');
  if (toggle && nav) {
    toggle.addEventListener('click', function () {
      var open = toggle.getAttribute('aria-expanded') === 'true';
      toggle.setAttribute('aria-expanded', String(!open));
      nav.classList.toggle('is-open', !open);
    });
    document.addEventListener('keydown', function (ev) {
      if (ev.key === 'Escape' && nav.classList.contains('is-open')) {
        toggle.click();
        toggle.focus();
      }
    });
  }

  /* Home page: hovering or focusing a home swaps the large preview */
  var chooser = document.querySelector('[data-chooser]');
  if (chooser) {
    var items = all(chooser, '[data-chooser-item]');
    var preview = chooser.querySelector('[data-chooser-preview]');
    var activate = function (item) {
      if (item.classList.contains('is-active')) return;
      items.forEach(function (it) { it.classList.toggle('is-active', it === item); });
      var tpl = item.parentNode.querySelector('template');
      if (tpl && preview) preview.innerHTML = tpl.innerHTML;
    };
    items.forEach(function (item) {
      item.addEventListener('mouseenter', function () { activate(item); });
      item.addEventListener('focus', function () { activate(item); });
    });
  }

  /* Homes page: filter by status and area */
  var filters = document.querySelector('[data-filters]');
  if (filters) {
    var state = { status: 'all', area: 'all' };
    var cards = all(document, '[data-home-card]');
    var buttons = all(filters, '[data-filter]');
    var count = document.querySelector('[data-filter-count]');
    var empty = document.querySelector('[data-filter-empty]');
    var apply = function () {
      var shown = 0;
      cards.forEach(function (card) {
        var match = (state.status === 'all' || card.getAttribute('data-status') === state.status) &&
                    (state.area === 'all' || card.getAttribute('data-area') === state.area);
        card.hidden = !match;
        if (match) shown += 1;
      });
      buttons.forEach(function (b) {
        b.setAttribute('aria-pressed', String(state[b.getAttribute('data-filter')] === b.getAttribute('data-value')));
      });
      if (count) count.textContent = shown === 1 ? 'Showing 1 home' : 'Showing ' + shown + ' homes';
      if (empty) empty.hidden = shown !== 0;
    };
    buttons.forEach(function (b) {
      b.addEventListener('click', function () {
        state[b.getAttribute('data-filter')] = b.getAttribute('data-value');
        apply();
      });
    });
    var reset = document.querySelector('[data-filter-reset]');
    if (reset) {
      reset.addEventListener('click', function () {
        state.status = 'all';
        state.area = 'all';
        apply();
      });
    }
  }

  /* Single home: photo viewer */
  var gallery = document.querySelector('[data-gallery]');
  var box = document.querySelector('[data-lightbox]');
  if (gallery && box && typeof box.showModal === 'function') {
    var slots = all(gallery, '[data-gallery-item]');
    var media = box.querySelector('[data-lb-media]');
    var counter = box.querySelector('[data-lb-count]');
    var current = 0;
    var show = function (i) {
      current = (i + slots.length) % slots.length;
      var tpl = slots[current].parentNode.querySelector('template');
      media.innerHTML = tpl ? tpl.innerHTML : '';
      counter.textContent = (current + 1) + ' of ' + slots.length;
    };
    slots.forEach(function (slot, i) {
      slot.addEventListener('click', function () {
        show(i);
        box.showModal();
      });
    });
    box.querySelector('[data-lb-prev]').addEventListener('click', function () { show(current - 1); });
    box.querySelector('[data-lb-next]').addEventListener('click', function () { show(current + 1); });
    box.querySelector('[data-lb-close]').addEventListener('click', function () { box.close(); });
    box.addEventListener('keydown', function (ev) {
      if (ev.key === 'ArrowLeft') show(current - 1);
      if (ev.key === 'ArrowRight') show(current + 1);
    });
    box.addEventListener('click', function (ev) {
      if (ev.target === box) box.close();
    });
    box.addEventListener('close', function () {
      if (slots[current]) slots[current].focus();
    });
  }

  /* Contact form: posts to the form service set in content/site.json */
  var form = document.querySelector('[data-contact-form]');
  if (form) {
    var status = form.querySelector('[data-form-status]');
    var modeTag = document.querySelector('meta[name="wdb-mode"]');
    var mode = modeTag ? modeTag.getAttribute('content') : 'live';
    var email = form.getAttribute('data-email');
    var loadedAt = Date.now();
    var say = function (msg) {
      status.textContent = msg;
      status.hidden = false;
    };
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (mode === 'preview') {
        say('Preview only. Nothing was sent.');
        return;
      }
      var endpoint = form.getAttribute('data-endpoint');
      if (!endpoint) {
        say('The form is not connected yet. Please email ' + email + '.');
        return;
      }
      /* Spam checks: a hidden field that people never see or fill in, and a form
         sent faster than anyone can type. Either one is dropped without a word. */
      var trap = form.querySelector('.hp input');
      if ((trap && trap.value) || Date.now() - loadedAt < 2500) {
        form.reset();
        say('Thanks. Your message is on its way.');
        return;
      }
      var button = form.querySelector('button[type="submit"]');
      button.disabled = true;
      /* FormSubmit takes JSON and answers { success: "true" }. Other services take the form as is. */
      var formSubmit = endpoint.indexOf('https://formsubmit.co/ajax/') === 0;
      var request = { method: 'POST', body: new FormData(form), headers: { Accept: 'application/json' } };
      if (formSubmit) {
        var data = {};
        new FormData(form).forEach(function (value, key) { data[key] = value; });
        data._subject = 'Website message' + (data.name ? ' from ' + data.name : '');
        data._template = 'table';
        data._captcha = 'false';
        request = { method: 'POST', body: JSON.stringify(data),
                    headers: { 'Content-Type': 'application/json', Accept: 'application/json' } };
      }
      fetch(endpoint, request)
        .then(function (res) {
          if (!res.ok) throw new Error('Request failed');
          return formSubmit ? res.json() : {};
        })
        .then(function (answer) {
          if (formSubmit && String(answer.success) !== 'true') throw new Error('Not sent');
          form.reset();
          say('Thanks. Your message is on its way.');
        })
        .catch(function () {
          say('The message did not send. Please email ' + email + ' instead.');
        })
        .then(function () { button.disabled = false; });
    });
  }
})();
