
  // Parse a free-text event time into real start/end dates.
  // Returns null (nothing found), 'allday', or {start, end}.
  // Event times on this site are free text ("7-9 PM", "10:30 AM", "All day"),
  // so this has to cope with ranges, missing minutes and bare hours.
  function parseTimeRange(text, dateStr) {
    const t = String(text || '').trim();
    if (!t) return null;
    if (/^\s*all\s*day/i.test(t)) return 'allday';

    const base = dateStr ? new Date(dateStr + 'T12:00:00') : new Date();
    const at = (h, m) => { const d = new Date(base); d.setHours(h, m, 0, 0); return d; };

    const range = t.match(/(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?\s*(?:-|–|—|to)\s*(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?/i);
    if (range) {
      let h1 = parseInt(range[1], 10), m1 = range[2] ? parseInt(range[2], 10) : 0;
      let h2 = parseInt(range[4], 10), m2 = range[5] ? parseInt(range[5], 10) : 0;
      const mer = (range[6] || range[3] || '').toUpperCase();
      // Guard against things that look like a range but are not: street
      // numbers ("13-379 Stephen St") and other non-times.
      if (h1 <= 23 && h2 <= 23) {
        if (mer === 'PM') { if (h1 < 12) h1 += 12; if (h2 < 12) h2 += 12; }
        else if (mer === 'AM') { if (h1 === 12) h1 = 0; if (h2 === 12) h2 = 0; }
        else if (h2 <= h1 && h2 < 12) { h2 += 12; }   // "9-5" means 09:00-17:00
        return { start: at(h1, m1), end: at(h2, m2) };
      }
    }

    // Single time: anchored at the start so an address number is not mistaken for a time.
    const single = t.match(/^\s*(?:(?:mon|tues?|wed(?:nes)?|thurs?|fri|sat|sun)[a-z]*\.?\s*,?\s*)?(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?/i);
    if (single) {
      let h = parseInt(single[1], 10), m = single[2] ? parseInt(single[2], 10) : 0;
      const mer = (single[3] || '').toUpperCase();
      if (mer === 'PM' && h < 12) h += 12;
      if (mer === 'AM' && h === 12) h = 0;
      return { start: at(h, m), end: at(h, m + 60) };
    }
    return null;
  }

  function addToCalendar(title, time, date) {
    const description = (time || '').trim();
    const locMatch = description.match(/·\s*([^·]+?)\s*(?:·|$)/);
    const location = locMatch ? locMatch[1].trim() : '';
    const parsed = parseTimeRange(description, date);
    const allDay = parsed === 'allday';
    const startDate = parsed && !allDay ? parsed.start
                                        : (date ? new Date(date + 'T12:00:00') : new Date());
    const endDate = parsed && !allDay ? parsed.end
                                      : new Date(startDate.getTime() + 60 * 60 * 1000);

    const pad = (n) => String(n).padStart(2, '0');
    const fmt = (d) => d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) + 'T' + pad(d.getHours()) + pad(d.getMinutes()) + '00';
    const fmtDay = (d) => d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate());
    const stamp = fmt(new Date());

    const escape = (val) => (val || '').replace(/\\/g, '\\\\').replace(/;/g, '\\;').replace(/,/g, '\\,').replace(/\n/g, '\\n');

    const ics = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//Pembina Valley Events//EN',
      'METHOD:REQUEST',
      'BEGIN:VEVENT',
      'UID:pembina-' + Date.now() + '@pembinaevents.ca',
      'DTSTAMP:' + stamp,
      ...(allDay
        ? ['DTSTART;VALUE=DATE:' + fmtDay(startDate),
           'DTEND;VALUE=DATE:' + fmtDay(new Date(startDate.getTime() + 86400000))]
        : ['DTSTART:' + fmt(startDate), 'DTEND:' + fmt(endDate)]),
      'SUMMARY:' + escape(title || 'Event'),
      'DESCRIPTION:' + escape(description || ''),
      location ? 'LOCATION:' + escape(location) : '',
      'STATUS:CONFIRMED',
      'TRANSP:OPAQUE',
      'END:VEVENT',
      'END:VCALENDAR'
    ].filter(Boolean).join('\n');

    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);

    if (/Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent)) {
      const newWin = window.open(url, '_blank');
      if (!newWin) {
        const a = document.createElement('a');
        a.href = url;
        a.download = (title || 'event').replace(/[^a-z0-9]+/gi, '_') + '.ics';
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } else {
      const a = document.createElement('a');
      a.href = url;
      a.download = (title || 'event').replace(/[^a-z0-9]+/gi, '_') + '.ics';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
  }

  // Add every event on one day to the visitor's personal calendar as a single
  // .ics file (imports cleanly into Google / Apple / Outlook).
  function addDayToCalendar(dateStr) {
    const dayEvents = (Array.isArray(EVENTS) ? EVENTS : [])
      .filter(ev => ev && ev.date === dateStr)
      .sort((a, b) => timeToSort(a.time) - timeToSort(b.time));
    if (!dayEvents.length) return;

    const pad = (n) => String(n).padStart(2, '0');
    const fmt = (d) => d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()) +
                      'T' + pad(d.getHours()) + pad(d.getMinutes()) + '00';
    const fmtDay = (d) => d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate());
    const stamp = fmt(new Date());
    const escape = (v) => (v || '').replace(/\\/g, '\\\\').replace(/;/g, '\\;')
                               .replace(/,/g, '\\,').replace(/\n/g, '\\n');

    const lines = [
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//Pembina Valley Events//EN',
      'METHOD:REQUEST',
    ];

    dayEvents.forEach((ev, i) => {
      const desc = (ev.time || '').trim();
      const parsed = parseTimeRange(desc, ev.date);
      const allDay = parsed === 'allday';
      const start = parsed && !allDay ? parsed.start : new Date((ev.date || dateStr) + 'T12:00:00');
      const end = parsed && !allDay ? parsed.end : new Date(start.getTime() + 60 * 60 * 1000);

      lines.push('BEGIN:VEVENT');
      lines.push('UID:pembina-day-' + (ev.id || dateStr) + '-' + i + '@pembinaevents.ca');
      lines.push('DTSTAMP:' + stamp);
      if (allDay) {
        lines.push('DTSTART;VALUE=DATE:' + fmtDay(start));
        lines.push('DTEND;VALUE=DATE:' + fmtDay(new Date(start.getTime() + 86400000)));
      } else {
        lines.push('DTSTART:' + fmt(start));
        lines.push('DTEND:' + fmt(end));
      }
      lines.push('SUMMARY:' + escape(ev.title || 'Event'));
      lines.push('DESCRIPTION:' + escape(desc));
      if (ev.location) lines.push('LOCATION:' + escape(ev.location));
      lines.push('STATUS:CONFIRMED');
      lines.push('TRANSP:OPAQUE');
      lines.push('END:VEVENT');
    });

    lines.push('END:VCALENDAR');
    const ics = lines.join('\r\n');

    const blob = new Blob([ics], { type: 'text/calendar;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const name = 'pembina-events-' + dateStr + '.ics';

    if (/Mobi|Android|iPhone|iPad|iPod/i.test(navigator.userAgent)) {
      const newWin = window.open(url, '_blank');
      if (!newWin) {
        const a = document.createElement('a');
        a.href = url;
        a.download = name;
        document.body.appendChild(a);
        a.click();
        a.remove();
      }
    } else {
      const a = document.createElement('a');
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
    }
    setTimeout(() => URL.revokeObjectURL(url), 2000);
  }

function combineDateTime(dateStr, timeStr) {
  const d = dateStr ? new Date(dateStr + 'T12:00:00') : new Date();
  const match = String(timeStr).match(/(\d{1,2}):(\d{2})\s*(AM|PM)?/i);
  if (!match) return d;
  let hours = parseInt(match[1], 10);
  const minutes = parseInt(match[2], 10);
  const meridiem = match[3] ? match[3].toUpperCase() : null;
  if (meridiem === 'PM' && hours < 12) hours += 12;
  if (meridiem === 'AM' && hours === 12) hours = 0;
  d.setHours(hours, minutes, 0, 0);
  return d;
}

  function renderDashboard() {
    const box = document.getElementById('dashboard-live');
    if (!box) return;
    box.innerHTML = '<p class="muted">Real traffic data comes from your analytics provider.</p><p class="muted">Check your Cloudflare dashboard for live visitor counts, page views, and traffic sources. Numbers should start appearing within 24–48 hours.</p>';
  }

  // Events are loaded from events.json by loadEvents(). No hardcoded list here.
  let EVENTS = [];
  // Local businesses/shops are loaded from businesses.json by loadBusinesses().
  let BUSINESSES = [];
  const isToday = (d) => new Date(d + 'T12:00:00').toDateString() === new Date().toDateString();

  const timeToSort = (timeStr) => {
    const t = String(timeStr).trim();
    const hourMatch = t.match(/(\d{1,2})(?::(\d{2}))?\s*(AM|PM)?/i);
    if (!hourMatch) return 9999;
    let hour = parseInt(hourMatch[1], 10);
    const minute = hourMatch[2] ? parseInt(hourMatch[2], 10) : 0;
    const meridiem = hourMatch[3] ? hourMatch[3].toUpperCase() : null;
    if (meridiem === 'PM' && hour < 12) hour += 12;
    if (meridiem === 'AM' && hour === 12) hour = 0;
    return hour * 100 + minute;
  };
  function buildUpcoming() {
    const body = document.getElementById('daily-events');
    if (!body) return;
    body.innerHTML = '';

    const days = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
    const monthNames = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    const today = new Date();
    today.setHours(0,0,0,0);
    const todayStr = today.getFullYear() + '-' +
      String(today.getMonth() + 1).padStart(2, '0') + '-' +
      String(today.getDate()).padStart(2, '0');
    const rangeEnd = new Date(today);
    rangeEnd.setDate(rangeEnd.getDate() + 6);

    const selectedTown = window._selectedTown || 'all';
    const searchQuery = window._searchQuery || '';
    const upcoming = EVENTS.filter(ev => {
      const d = new Date(ev.date + 'T12:00:00');
      if (d <= today || d > rangeEnd) return false;
      // Town filter
      if (selectedTown !== 'all') {
        const loc = ((ev.time || '') + ' ' + (ev.location || '') + ' ' + (ev.town || '')).toLowerCase();
        if (!loc.includes(selectedTown.toLowerCase())) return false;
      }
      // Search filter
      if (searchQuery) {
        const title = (ev.title || '').toLowerCase();
        const loc = (ev.time || '').toLowerCase();
        if (!title.includes(searchQuery) && !loc.includes(searchQuery)) return false;
      }
      return true;
    }).sort((a, b) => a.date.localeCompare(b.date) || timeToSort(a.time) - timeToSort(b.time));

    const grouped = {};
    upcoming.forEach(ev => {
      if (!grouped[ev.date]) grouped[ev.date] = [];
      grouped[ev.date].push(ev);
    });

    Object.keys(grouped).sort().forEach(dateStr => {
      const d = new Date(dateStr + 'T12:00:00');
      const section = document.createElement('div');
      section.className = 'day-section';
      const dateLabel = document.createElement('div');
      dateLabel.className = 'day-header';
      dateLabel.dataset.expanded = 'false';
      dateLabel.innerHTML = '<span class="day-toggle"></span>' + days[d.getDay()] + ', ' + monthNames[d.getMonth()].slice(0,3) + ' ' + d.getDate() + ' <span class="event-count">' + grouped[dateStr].length + '</span>';
      dateLabel.addEventListener('click', () => {
        const expanded = dateLabel.dataset.expanded === 'true';
        dateLabel.dataset.expanded = String(!expanded);
        dateLabel.classList.toggle('expanded', !expanded);
        list.classList.toggle('hidden-events', expanded);
      });
      section.appendChild(dateLabel);

      const list = document.createElement('div');
      list.className = 'event-list hidden-events';
      grouped[dateStr].sort((a, b) => timeToSort(a.time) - timeToSort(b.time)).forEach(ev => {
        const item = document.createElement('div');
        item.className = 'day-event bubble';
        item.dataset.category = ev.category;
        const copyText = (ev.title + '\n' + ev.time).trim();
        item.innerHTML = '<a class="event-link" href="' + ev.link + '" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;"><span class="title">' + ev.title + '</span></a><span class="time">' + ev.time + '</span><button class="copy-btn" data-copy="' + copyText.replace(/"/g, '&quot;') + '">Copy</button>';
        list.appendChild(item);
      });
      section.appendChild(list);
      body.appendChild(section);
    });

    if (!upcoming.length) {
      body.innerHTML = '<div class="muted" style="padding:10px;">No events in the next 6 days.</div>';
    }

    const openTown = document.getElementById('open-town-page');
    if (openTown) {
      if (selectedTown && selectedTown !== 'all') {
        const slug = String(selectedTown).toLowerCase().replace(/\s+/g, '-');
        openTown.hidden = false;
        openTown.setAttribute('href', '/' + slug + '/');
        openTown.textContent = 'See all ' + selectedTown + ' events →';
      } else {
        openTown.hidden = true;
      }
    }
  }
  function buildActivityWeek() {
    const days = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
    const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    const now = new Date();
    const year = now.getFullYear();
    const startMonth = now.getMonth();
    const today = new Date(year, startMonth, now.getDate());
    const monthsToShow = 2;

    const body = document.getElementById('act-days');
    if (!body) return;
    body.innerHTML = '';

    const eventsByDate = {};
    const add = (dateStr, ev) => {
      const parts = dateStr.split('-');
      const evDate = new Date(+parts[0], +parts[1] - 1, +parts[2]);
      if (evDate < today) return;
      if (!eventsByDate[dateStr]) eventsByDate[dateStr] = [];
      eventsByDate[dateStr].push(ev);
    };

    const dow = (y, m, d) => new Date(y, m, d).getDay();
    const fmt = (y, m, d) => `${y}-${String(m+1).padStart(2,'0')}-${String(d).padStart(2,'0')}`;

    // Merge events from EVENTS array so one-off events appear on Activities page
    EVENTS.forEach(ev => {
      if (ev.date >= fmt(year, startMonth, 1)) {
        const parts = ev.date.split('-');
        const evDate = new Date(+parts[0], +parts[1] - 1, +parts[2]);
        if (evDate >= today) {
          if (!eventsByDate[ev.date]) eventsByDate[ev.date] = [];
          eventsByDate[ev.date].push(ev);
        }
      }
    });

    // No hardcoded events. All content comes from EVENTS (loaded from events.json).

    const monthNames = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    const sortedDates = Object.keys(eventsByDate).sort();
    if (!sortedDates.length) {
      body.innerHTML = '<div class="muted" style="padding:10px;">No upcoming events in the next 2 months.</div>';
      return;
    }

    sortedDates.forEach(dateStr => {
      const evDate = new Date(dateStr + 'T12:00:00');

      if (!eventsByDate[dateStr] || !eventsByDate[dateStr].length) return;

      const section = document.createElement('div');
      section.className = 'day-section';
      section.dataset.date = dateStr;
      const dateLabel = document.createElement('div');
      dateLabel.className = 'day-header';
      dateLabel.dataset.expanded = 'false';
      dateLabel.innerHTML = '<span class="day-toggle"></span>' + days[evDate.getDay()] + ', ' + monthNames[evDate.getMonth()].slice(0,3) + ' ' + evDate.getDate() + ' <span class="event-count">' + eventsByDate[dateStr].length + '</span><button class="day-cal-btn" data-add-day="' + dateStr + '" title="Add all ' + eventsByDate[dateStr].length + ' events to your calendar">📅 Add all</button>';
      dateLabel.addEventListener('click', () => {
        const expanded = dateLabel.dataset.expanded === 'true';
        dateLabel.dataset.expanded = String(!expanded);
        dateLabel.classList.toggle('expanded', !expanded);
        list.classList.toggle('hidden-events', expanded);
      });
      section.appendChild(dateLabel);

      const list = document.createElement('div');
      list.className = 'event-list hidden-events';
      eventsByDate[dateStr].sort((a, b) => timeToSort(a.time) - timeToSort(b.time)).forEach(ev => {
        const item = document.createElement('div');
        item.className = 'day-event bubble';
        item.dataset.category = ev.category;
        const copyText = (ev.title + '\n' + ev.time).trim();
        item.innerHTML = '<a class="event-link" href="' + ev.link + '" target="_blank" rel="noopener" style="color:inherit;text-decoration:none;"><span class="title">' + ev.title + '</span></a><span class="time">' + ev.time + '</span><button class="copy-btn" data-copy="' + copyText.replace(/"/g, '&quot;') + '">Copy</button>';
        list.appendChild(item);
      });
      section.appendChild(list);
      body.appendChild(section);
    });
  }

  
  function buildToday() {
    const container = document.getElementById('today-events');
    const label = document.getElementById('today-date-label');
    if (!container) return;

    container.innerHTML = '';

    const now = new Date();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;
    const monthNames = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    if (label) {
      label.textContent = `${monthNames[now.getMonth()]} ${now.getDate()}, ${now.getFullYear()}`;
    }

    const searchQuery = window._searchQuery || '';
    const todays = EVENTS.filter(ev => ev.date === todayStr && (!searchQuery || (ev.title || '').toLowerCase().includes(searchQuery) || (ev.time || '').toLowerCase().includes(searchQuery)));

    if (!todays.length) {
      container.innerHTML = '<p class="muted">No events scheduled for today.</p>' +
        '<div class="spacer"></div>';
      return;
    }

    todays.sort((a, b) => timeToSort(a.time) - timeToSort(b.time));
    todays.forEach(ev => {
      const el = document.createElement('a');
      el.className = 'day-event bubble';
      el.href = ev.link || '#';
      el.target = '_blank';
      el.rel = 'noopener';
      el.dataset.category = ev.category;
      el.innerHTML = `<span class="title">${ev.title}</span><span class="time">· ${ev.time}</span><div class="export-row"><button class="export-btn" data-export="ics" data-title="${ev.title.replace(/"/g, '&quot;')}" data-time="${ev.time.replace(/"/g, '&quot;')}" data-date="${ev.date}">📅 Add to Calendar</button></div>`;
      container.appendChild(el);
    });
  }
  function activatePage(page) {
    try {
      document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
      document.querySelectorAll('.nav-link').forEach(n => n.classList.remove('active'));
      const el = document.getElementById('page-' + page);
      if (el) el.classList.add('active');
      document.querySelectorAll('.nav-link').forEach(l => {
        if (l.dataset.page === page) l.classList.add('active');
      });
      if (page === 'home') { try { renderFeatured(); buildUpcoming(); buildCalendar('home-calendar-container'); } catch (e) { console.error(e); } }
      if (page === 'calendar') { try { buildCalendar('calendar-container'); } catch (e) { console.error(e); } }
      try { buildToday(); } catch (e) { console.error(e); }
      if (page === 'activities') { try { buildActivityWeek(); } catch (e) { console.error(e); } }
      if (page === 'family') { try { renderFamilyEvents(); } catch (e) { console.error(e); } }
      if (page === 'fundraiser') { try { renderFundraisers(); } catch (e) { console.error(e); } }
      if (page === 'bargains') { try { renderBargains(); } catch (e) { console.error(e); } }
      if (page === 'weather') { try { loadWeather(); } catch (e) { console.error(e); } }
      if (page === 'search') { try { initSearchPage(); } catch (e) { console.error(e); } }
    } catch (e) {
      console.error('activatePage error', e);
      document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
      const home = document.getElementById('page-home');
      if (home) home.classList.add('active');
    }
  }

  document.querySelectorAll('[data-page]').forEach(link => {
    link.addEventListener('click', (e) => {
      e.preventDefault();
      activatePage(link.dataset.page);
    });
  });

  
  // ── Calendar ──────────────────────────────────────────────────────────────
  // Renders purely from EVENTS (loaded from events.json). No hardcoded data.
  let CAL_YEAR = new Date().getFullYear();
  let CAL_MONTH = new Date().getMonth();
  let CAL_SELECTED = null;

  function buildCalendar(targetId) {
    const container = document.getElementById(targetId || 'calendar-container');
    if (!container) return;
    const scope = targetId || 'calendar-container';

    const now = new Date();
    const monthNames = ['January','February','March','April','May','June','July',
                        'August','September','October','November','December'];
    const dayNames = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];

    const year = CAL_YEAR;
    const month = CAL_MONTH;
    const firstDay = new Date(year, month, 1).getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const todayStr = `${now.getFullYear()}-${String(now.getMonth()+1).padStart(2,'0')}-${String(now.getDate()).padStart(2,'0')}`;

    // Build a date->events map from EVENTS
    const eventsByDate = {};
    (Array.isArray(EVENTS) ? EVENTS : []).forEach(ev => {
      if (!ev || !ev.date) return;
      if (!eventsByDate[ev.date]) eventsByDate[ev.date] = [];
      eventsByDate[ev.date].push(ev);
    });

    let html = `<div class="calendar-header">
      <div class="calendar-nav">
        <button class="cal-nav-btn" data-cal-nav="prev" title="Previous month">‹</button>
      </div>
      <div class="calendar-title">${monthNames[month]} ${year}</div>
      <div class="calendar-nav">
        <button class="cal-nav-btn" data-cal-nav="next" title="Next month">›</button>
      </div>
    </div>`;

    html += `<div class="calendar-days-header">`;
    dayNames.forEach(d => { html += `<div class="cal-day-name">${d}</div>`; });
    html += `</div><div class="calendar-grid">`;

    for (let i = 0; i < firstDay; i++) html += `<div class="calendar-day empty"></div>`;

    for (let d = 1; d <= daysInMonth; d++) {
      const dateStr = `${year}-${String(month+1).padStart(2,'0')}-${String(d).padStart(2,'0')}`;
      const dayEvents = eventsByDate[dateStr] || [];
      const isToday = dateStr === todayStr ? ' today' : '';
      const hasEvents = dayEvents.length > 0 ? ' has-events' : '';
      const isSelected = CAL_SELECTED === dateStr ? ' selected' : '';

      html += `<div class="calendar-day${isToday}${hasEvents}${isSelected}" data-date="${dateStr}">
        <div class="day-number">${d}</div>`;
      dayEvents.slice(0, 3).forEach(ev => {
        html += `<div class="day-chip" data-category="${ev.category || 'community'}">${(ev.title || '').replace(/</g,'&lt;').slice(0,22)}</div>`;
      });
      if (dayEvents.length > 3) {
        html += `<div class="day-chip" data-category="more">+${dayEvents.length - 3} more</div>`;
      }
      if (dayEvents.length) {
        html += `<button class="cal-add-btn" data-add-day="${dateStr}" title="Add all ${dayEvents.length} events to your calendar">📅</button>`;
      }
      html += `</div>`;
    }
    html += `</div>`;

    container.innerHTML = html;

    // Wire navigation (scoped to this container so multiple calendars coexist)
    const prev = container.querySelector('[data-cal-nav="prev"]');
    const next = container.querySelector('[data-cal-nav="next"]');
    if (prev) prev.addEventListener('click', () => { CAL_MONTH--; if (CAL_MONTH < 0) { CAL_MONTH = 11; CAL_YEAR--; } buildCalendar(scope); });
    if (next) next.addEventListener('click', () => { CAL_MONTH++; if (CAL_MONTH > 11) { CAL_MONTH = 0; CAL_YEAR++; } buildCalendar(scope); });

    // Wire day clicks → jump to Activities page and expand that day
    container.querySelectorAll('.calendar-day:not(.empty)').forEach(cell => {
      cell.addEventListener('click', () => {
        const ds = cell.dataset.date;
        CAL_SELECTED = ds;
        // Switch to Activities page and expand the clicked day
        activatePage('activities');
        expandActivityDay(ds);
      });
    });
  }

  // Expand a specific day's section on the Activities page (called from calendar day click)
  function expandActivityDay(dateStr) {
    const section = document.querySelector(`.day-section[data-date="${dateStr}"]`);
    if (!section) return;
    const header = section.querySelector('.day-header');
    const list = section.querySelector('.event-list');
    if (header && list) {
      header.dataset.expanded = 'true';
      header.classList.add('expanded');
      list.classList.remove('hidden-events');
    }
    // Scroll to the section
    section.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  // ── Fundraisers ─────────────────────────────────────────────────────────
  const FUNDRAISERS = [
    {
      title: "Meal Train for The Janzen Family",
      date: "Ongoing",
      time: "Pembina Valley, MB",
      link: "https://mealtrain.com/z6ml4r",
      description: "Friends are organising meals for the Janzen family after the birth of their 4th baby girl. Mary is dealing with varicose veins, worse postpartum, and has been told to rest - a meal brings real relief.",
      source: "MealTrain",
      category: "charity"
    },
    {
      title: "Support Pembina Valley Events",
      date: "Ongoing",
      time: "Pembina, MB",
      link: "https://www.buymeacoffee.com/ViktordeBoom",
      description: "If you like this website and want to support me for future endeavors, please support me by buying me a coffee.",
      source: "BuyMeACoffee",
      category: "support"
    },
    {
      title: "Help Peter Wolfe get vision-saving eye surgery",
      date: "Ongoing",
      time: "Winkler, MB",
      link: "https://www.gofundme.com/f/help-peter-wolfe-get-vision-saving-eye-surgery",
      description: "Peter and Anna Wolfe from Winkler. Peter has lost 80% vision in one eye and needs surgery within two weeks to save his eyesight.",
      source: "GoFundMe",
      category: "medical"
    },
    {
      title: "Tragic Car Accident Takes Father, Leaves Children in Winkler",
      date: "Ongoing",
      time: "Winkler, MB",
      link: "https://www.gofundme.com/f/tragic-car-accident-takes-father-leaves-children-in-winkler",
      description: "For Miriam & Samuel James-Decker family. Father Samuel died in a car accident March 7, 2026, leaving 5 children from teen to infant.",
      source: "GoFundMe",
      category: "emergency"
    },
    {
      title: "Big Brothers Big Sisters of the Pembina Valley — 50th Anniversary Campaign",
      date: "Ongoing",
      time: "Pembina Valley, MB",
      link: "https://www.facebook.com/BigBrothersBigSistersOfMordenWinkler/",
      description: "Help us raise $50,000 in the last 50 days of our 50th Anniversary to open 50 Doors for youth in the Pembina Valley.",
      source: "Facebook",
      category: "charity"
    },
    {
      title: "Traumatic Brain Injury Recovery Fund (Darla Storey-Younger)",
      date: "Ongoing",
      time: "Winkler, MB",
      link: "https://www.gofundme.com/f/ka6crb-donations-for-darla",
      description: "Recovery fund for Darla after a traumatic brain injury sustained in a vehicle vs pedestrian accident.",
      source: "GoFundMe",
      category: "medical"
    },
    {
      title: "Cover Legal Fees for Henry Suderman",
      date: "Ongoing",
      time: "Carman, MB",
      link: "https://www.gofundme.com/f/cover-legal-fees-for-henry-suderman",
      description: "Legal fee fundraiser for an incident near Carman, Manitoba in August 2026.",
      source: "GoFundMe",
      category: "emergency"
    }
  ];

  function renderFundraisers() {
    const box = document.getElementById('fundraiser-list');
    if (!box) return;

    function drawFundraisers(list, updated) {
      box.innerHTML = '';
      const today = bargainsToday();
      const active = (list || []).filter(fr => fr && (!fr.valid_until || fr.valid_until >= today));
      active.forEach(fr => {
      const card = document.createElement('div');
      card.className = 'day-event bubble';
      card.style.marginBottom = '12px';
      card.style.padding = '14px';

      const badgeColor = fr.category === 'medical' ? '#dc2626' : fr.category === 'emergency' ? '#f59e0b' : fr.category === 'support' ? '#0d9488' : '#10b981';
      const badgeText = fr.category === 'medical' ? 'Medical' : fr.category === 'emergency' ? 'Emergency' : fr.category === 'support' ? 'Support Site' : 'Charity';

      card.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:10px;">
          <div style="flex:1;">
            <div style="font-weight:800;font-size:0.95rem;color:#f1f5f9;">${fr.title.replace(/</g,'&lt;')}</div>
            <div style="color:#6b7280;font-size:0.82rem;margin-top:4px;">${fr.time} · ${fr.date}</div>
            <div style="color:#94a3b8;font-size:0.82rem;margin-top:6px;line-height:1.5;">${fr.description.replace(/</g,'&lt;')}</div>
          </div>
          <div style="text-align:right;flex-shrink:0;">
            <span style="display:inline-block;padding:3px 10px;border-radius:999px;font-size:0.7rem;font-weight:800;background:${badgeColor};color:#0f172a;">${badgeText}</span>
            <div style="margin-top:6px;font-size:0.68rem;color:#64748b;">${fr.source}</div>
          </div>
        </div>
        <div class="export-row" style="margin-top:10px;">
          <a class="export-btn" href="${fr.link}" target="_blank" rel="noopener" style="text-decoration:none;">Visit Fundraiser</a>
        </div>
      `;
      box.appendChild(card);
      });
      if (updated) {
        const note = document.createElement('p');
        note.className = 'muted';
        note.style.cssText = 'font-size:0.78rem;margin-top:8px;';
        note.textContent = 'Last updated: ' + updated;
        box.appendChild(note);
      }
    }

    fetch('fundraisers.json', { cache: 'no-store' })
      .then(r => { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(data => {
        const list = Array.isArray(data) ? data : (data.fundraisers || FUNDRAISERS);
        drawFundraisers(list, data.updated || '');
      })
      .catch(() => drawFundraisers(FUNDRAISERS, ''));
  }

  function bargainsToday() {
    return new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/Winnipeg',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit'
    }).format(new Date());
  }

  function dealIsExpired(d, today) {
    return !!(d.valid_until && d.valid_until < today);
  }

  function formatDealDates(d) {
    const today = bargainsToday();
    const from = d.valid_from || '';
    const until = d.valid_until;
    const expired = dealIsExpired(d, today);
    const parts = [];
    if (d.schedule) parts.push(d.schedule);
    if (from) parts.push('Starts ' + from);
    if (until) parts.push('Ends ' + until);
    if (!until) parts.push('Confirm with business');
    if (expired) parts.push('Expired');
    return parts.join(' · ');
  }

  function dealTag(category) {
    if (category === 'Pizza') return { cls: 'tag-pizza', label: 'Pizza' };
    if (category === 'Event') return { cls: 'tag-event', label: 'Event' };
    if (category === 'Grocery') return { cls: 'tag-rest', label: 'Grocery' };
    if (category === 'Shop') return { cls: 'tag-rest', label: 'Shop' };
    return { cls: 'tag-rest', label: category || 'Restaurant' };
  }

  function escapeDealText(value) {
    return String(value == null ? '' : value).replace(/</g, '&lt;').replace(/"/g, '&quot;');
  }

  function dealPhoneHref(phone) {
    const raw = String(phone || '').trim();
    if (!raw) return '';
    const digits = raw.replace(/[^\d+]/g, '');
    return digits ? 'tel:' + digits : '';
  }

  function dealMatchesFilter(d, filter) {
    if (filter === 'all') return true;
    if (filter === 'pizza') return d.category === 'Pizza';
    if (filter === 'shop') return d.category === 'Grocery' || d.category === 'Shop';
    if (filter === 'rest') return d.category !== 'Pizza' && d.category !== 'Event' && d.category !== 'Grocery' && d.category !== 'Shop';
    return d.category === 'Event';
  }

  function dealSearchText(d) {
    return [d.name, d.deal, d.price, d.location, d.address, d.category, d.notes, d.phone, d.schedule]
      .map(v => String(v || '').toLowerCase())
      .join(' ');
  }

  const bargainView = {
    deals: [],
    dealsUpdated: '',
    activeFilter: 'all',
    townFilter: '',
    query: '',
    sortMode: 'town',
    shown: 6,
    pageSize: 6,
    loaded: false
  };

  function renderBargains() {
    const box = document.getElementById('bargain-list');
    if (!box) return;

    const countEl = document.getElementById('deal-count');
    const searchEl = document.getElementById('deal-search');
    const sortEl = document.getElementById('deal-sort');

    if (bargainView.loaded) {
      renderDealCards();
      bindBargainControls();
      return;
    }

    box.innerHTML = '';
    fetch('deals.json', { cache: 'no-store' })
      .then(r => r.json())
      .then(data => {
        bargainView.dealsUpdated = data.updated || '';
        const today = bargainsToday();
        bargainView.deals = (data.deal_sources || []).filter(d => d && !dealIsExpired(d, today));
        bargainView.loaded = true;
        renderDealCards();
        bindBargainControls();
      })
      .catch(() => {
        box.innerHTML = '<p class="muted" style="padding:12px;">Deals loading failed — please refresh.</p>';
      });

    function visibleDeals() {
      const today = bargainsToday();
      const q = bargainView.query.trim().toLowerCase();
      const list = bargainView.deals.filter(d => {
        if (dealIsExpired(d, today)) return false;
        if (!dealMatchesFilter(d, bargainView.activeFilter)) return false;
        if (bargainView.townFilter && String(d.location || '') !== bargainView.townFilter) return false;
        if (q && dealSearchText(d).indexOf(q) === -1) return false;
        return true;
      });
      list.sort((a, b) => {
        if (bargainView.sortMode === 'verified') {
          const av = String(a.lastVerified || '');
          const bv = String(b.lastVerified || '');
          if (av !== bv) return bv.localeCompare(av);
        }
        const townCmp = String(a.location || '').localeCompare(String(b.location || ''));
        if (townCmp) return townCmp;
        return String(a.name || '').localeCompare(String(b.name || ''));
      });
      return list;
    }

    function renderDealCards() {
      box.innerHTML = '';
      const list = visibleDeals();
      const slice = list.slice(0, bargainView.shown);
      slice.forEach(d => {
        const tag = dealTag(d.category);
        const card = document.createElement('article');
        card.className = 'deal-card';
        const headline = escapeDealText(d.deal || d.name || 'Deal');
        const price = d.price ? '<div class="deal-price">' + escapeDealText(d.price) + '</div>' : '';
        const town = d.location ? '<button type="button" class="deal-chip deal-town" data-town="' + escapeDealText(d.location) + '">' + escapeDealText(d.location) + '</button>' : '';
        const phoneHref = dealPhoneHref(d.phone);
        const phone = phoneHref ? '<a class="deal-chip deal-phone" href="' + escapeDealText(phoneHref) + '">' + escapeDealText(d.phone) + '</a>' : '';
        const verifiedBit = d.lastVerified ? ' · Last verified: ' + escapeDealText(d.lastVerified) : '';
        const deliveryBit = d.delivery ? ' · ' + escapeDealText(d.delivery) : '';
        const addressBit = d.address ? escapeDealText(d.address) : '';
        card.innerHTML =
          '<div class="deal-top"><h3 class="deal-headline">' + headline + '</h3>' + price + '</div>' +
          '<div class="deal-name">' + escapeDealText(d.name || '') + '<span class="deal-tag ' + tag.cls + '">' + tag.label + '</span></div>' +
          '<div class="deal-chips">' + town + phone + '</div>' +
          (addressBit ? '<div class="deal-meta">' + addressBit + '</div>' : '') +
          '<div class="deal-meta">' + escapeDealText(formatDealDates(d)) + deliveryBit + verifiedBit + '</div>' +
          (d.notes ? '<div class="deal-meta">' + escapeDealText(d.notes) + '</div>' : '') +
          '<a class="deal-link" href="' + escapeDealText(d.url || '#') + '" target="_blank" rel="noopener">Visit / Order</a>';
        box.appendChild(card);
      });
      if (!list.length) {
        box.innerHTML = '<p class="muted" style="padding:12px;">No current bargains in this filter.</p>';
      } else if (bargainView.shown < list.length) {
        const more = document.createElement('button');
        more.type = 'button';
        more.className = 'deal-more';
        more.textContent = 'Show more deals (' + (list.length - bargainView.shown) + ' left)';
        more.addEventListener('click', () => {
          bargainView.shown += bargainView.pageSize;
          renderDealCards();
        });
        box.appendChild(more);
        if ('IntersectionObserver' in window) {
          const watcher = new IntersectionObserver((entries) => {
            if (entries.some(entry => entry.isIntersecting)) {
              watcher.disconnect();
              bargainView.shown += bargainView.pageSize;
              renderDealCards();
            }
          }, { rootMargin: '120px' });
          watcher.observe(more);
        }
      }
      const note = document.createElement('p');
      note.className = 'notes-text';
      note.textContent = 'Deals change often — always confirm current offers with the business. Last updated: ' + (bargainView.dealsUpdated || 'unknown');
      box.appendChild(note);
      if (countEl) {
        countEl.textContent = list.length + (list.length === 1 ? ' deal' : ' deals') +
          (bargainView.townFilter ? ' in ' + bargainView.townFilter : '') +
          (bargainView.shown < list.length ? ' · showing ' + Math.min(bargainView.shown, list.length) : '');
      }
    }

    function bindBargainControls() {
      const filterBtns = document.querySelectorAll('#page-bargains .filter-btn');
      filterBtns.forEach(btn => {
        if (btn.dataset.bound === '1') return;
        btn.dataset.bound = '1';
        btn.addEventListener('click', () => {
          filterBtns.forEach(b => b.classList.remove('active'));
          btn.classList.add('active');
          bargainView.activeFilter = btn.dataset.filter || 'all';
          bargainView.shown = bargainView.pageSize;
          renderDealCards();
        });
      });

      if (searchEl && searchEl.dataset.bound !== '1') {
        searchEl.dataset.bound = '1';
        searchEl.addEventListener('input', () => {
          bargainView.query = searchEl.value || '';
          bargainView.shown = bargainView.pageSize;
          renderDealCards();
        });
      }
      if (sortEl && sortEl.dataset.bound !== '1') {
        sortEl.dataset.bound = '1';
        sortEl.addEventListener('change', () => {
          bargainView.sortMode = sortEl.value === 'verified' ? 'verified' : 'town';
          bargainView.shown = bargainView.pageSize;
          renderDealCards();
        });
      }
      if (box.dataset.bound !== '1') {
        box.dataset.bound = '1';
        box.addEventListener('click', (ev) => {
          const chip = ev.target.closest('.deal-town');
          if (!chip) return;
          const town = chip.getAttribute('data-town') || '';
          bargainView.townFilter = bargainView.townFilter === town ? '' : town;
          bargainView.shown = bargainView.pageSize;
          renderDealCards();
        });
      }
    }
  }

  // ===================== SEARCH ENGINE =====================
  // Google-style search over the events index: weighted fields, typo
  // tolerance, phrase boost, instant results and suggestions. Client-side
  // only — no backend, works on the static Pages host.

  const SEARCH_STOPWORDS = new Set([
    'a','an','the','and','or','of','in','on','at','to','for','with','by','is','are',
    'was','were','be','been','near','my','me','i','what','when','where','show','find',
    'list','all','upcoming','event','events','this','that','it','its','from','as',
    'into','about','there','here','any','do','does','can','could','you','your'
  ]);

  function stemSearchToken(t) {
    if (t.length > 4 && t.endsWith('ies')) return t.slice(0, -3) + 'y';
    if (t.length > 5 && t.endsWith('ing')) return t.slice(0, -3);
    if (t.length > 4 && t.endsWith('ed')) return t.slice(0, -2);
    if (t.length > 4 && t.endsWith('es')) return t.slice(0, -2);
    if (t.length > 3 && t.endsWith('s') && !t.endsWith('ss')) return t.slice(0, -1);
    return t;
  }

  function searchTokens(text) {
    return String(text == null ? '' : text)
      .toLowerCase()
      .replace(/['’]/g, '')
      .split(/[^a-z0-9]+/)
      .filter(Boolean)
      .map(stemSearchToken)
      .filter(t => t.length > 1 && !SEARCH_STOPWORDS.has(t));
  }

  function searchEditDistance(a, b) {
    if (a === b) return 0;
    const m = a.length, n = b.length;
    if (!m) return n;
    if (!n) return m;
    let prev = new Array(n + 1);
    for (let j = 0; j <= n; j++) prev[j] = j;
    for (let i = 1; i <= m; i++) {
      const cur = [i];
      for (let j = 1; j <= n; j++) {
        cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      }
      prev = cur;
    }
    return prev[n];
  }

  let SEARCH_INDEX = null;
  let SEARCH_BY_LEN = null;

  function buildSearchIndex() {
    SEARCH_INDEX = [];
    const vocab = new Set();
    const indexDoc = (doc) => {
      const weights = new Map();
      const add = (text, weight) => {
        searchTokens(text).forEach(tok => {
          vocab.add(tok);
          weights.set(tok, Math.max(weights.get(tok) || 0, weight));
        });
      };
      add(doc.title, 10);
      add(doc.loc, 6);
      add(doc.cat, 4);
      add(doc.src, 3);
      add(doc.desc, 2);
      doc.weights = weights;
      doc.titleLower = String(doc.title || '').toLowerCase();
      doc.haystack = (doc.title + ' ' + doc.loc + ' ' + doc.desc + ' ' + doc.cat + ' ' + doc.src).toLowerCase();
      SEARCH_INDEX.push(doc);
    };

    EVENTS.forEach(ev => {
      const title = String(ev.title || '');
      const loc = String(ev.time || '') + ' ' + String(ev.location || '');
      const desc = String(ev.description || '');
      const cat = String(ev.category || '');
      const src = String(ev.source || '');
      indexDoc({
        kind: 'event',
        ev: ev,
        title: title,
        loc: loc,
        desc: desc,
        cat: cat,
        src: src,
        date: String(ev.date || '')
      });
    });

    BUSINESSES.forEach(biz => {
      const title = String(biz.name || '');
      const loc = String(biz.town || '') + ' ' + String(biz.address || '');
      const desc = String(biz.description || '');
      const cat = String(biz.category || '');
      const src = String(biz.source || '');
      indexDoc({
        kind: 'business',
        biz: biz,
        title: title,
        loc: loc,
        desc: desc,
        cat: cat,
        src: src,
        date: ''
      });
    });

    SEARCH_BY_LEN = new Map();
    vocab.forEach(t => {
      if (!SEARCH_BY_LEN.has(t.length)) SEARCH_BY_LEN.set(t.length, []);
      SEARCH_BY_LEN.get(t.length).push(t);
    });
    return SEARCH_INDEX;
  }

  function typoCandidates(term) {
    const out = [];
    [term.length - 1, term.length, term.length + 1].forEach(len => {
      const bucket = SEARCH_BY_LEN.get(len);
      if (bucket) out.push.apply(out, bucket);
    });
    return out;
  }

  function scoreSearchDoc(doc, terms, phrase) {
    let score = 0;
    let matched = 0;
    for (let i = 0; i < terms.length; i++) {
      const term = terms[i];
      let best = doc.weights.get(term) || 0;
      if (!best && term.length >= 3) {
        doc.weights.forEach((w, tok) => {
          if (tok.charAt(0) === term.charAt(0) && tok.startsWith(term)) {
            best = Math.max(best, w * 0.7);
          }
        });
      }
      if (!best && term.length >= 4) {
        const cands = typoCandidates(term);
        for (let c = 0; c < cands.length; c++) {
          const tok = cands[c];
          if (searchEditDistance(term, tok) === 1) {
            const w = doc.weights.get(tok) || 0;
            if (w) { best = Math.max(best, w * 0.5); break; }
          }
        }
      }
      if (best) { score += best; matched++; }
    }
    if (!score) return 0;
    if (phrase && doc.titleLower.indexOf(phrase) !== -1) score += 12;
    else if (phrase && doc.haystack.indexOf(phrase) !== -1) score += 5;
    if (matched === terms.length && terms.length > 1) score += 6;
    if (doc.kind === 'event') {
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      const d = new Date(doc.date + 'T12:00:00');
      const days = Math.round((d - today) / 86400000);
      if (days >= 0 && days <= 14) score += 3;
      else if (days > 14 && days <= 60) score += 1;
    }
    return score;
  }

  function runSearch(query, options) {
    options = options || {};
    if (!SEARCH_INDEX) buildSearchIndex();
    const phrase = String(query == null ? '' : query).toLowerCase().trim();
    const terms = searchTokens(phrase);
    const wantKind = options.kind || '';
    if (!terms.length) {
      if (!wantKind) {
        return { results: [], terms: [], phrase: phrase, total: 0, truncated: false, kind: '' };
      }
      // Browse mode: list everything of one kind (no query needed).
      const all = [];
      for (let i = 0; i < SEARCH_INDEX.length; i++) {
        const doc = SEARCH_INDEX[i];
        if (doc.kind === wantKind) all.push({ kind: doc.kind, ev: doc.ev, biz: doc.biz, score: 1 });
      }
      all.sort((a, b) => String(a.biz ? a.biz.name : a.ev.title).localeCompare(String(b.biz ? b.biz.name : b.ev.title)));
      const limited = options.limit ? all.slice(0, options.limit) : all;
      return { results: limited, terms: [], phrase: phrase, total: all.length, truncated: limited.length < all.length, kind: wantKind };
    }
    let results = [];
    for (let i = 0; i < SEARCH_INDEX.length; i++) {
      const doc = SEARCH_INDEX[i];
      if (wantKind && doc.kind !== wantKind) continue;
      const score = scoreSearchDoc(doc, terms, phrase);
      if (score) results.push({ kind: doc.kind, ev: doc.ev, biz: doc.biz, score: score });
    }
    results.sort((a, b) => b.score - a.score ||
      (a.kind === 'event' && b.kind === 'event' ? String(a.ev.date).localeCompare(String(b.ev.date)) : 0));
    const total = results.length;
    const limited = options.limit ? results.slice(0, options.limit) : results;
    return { results: limited, terms: terms, phrase: phrase, total: total, truncated: limited.length < total, kind: wantKind };
  }

  function suggestCorrection(query) {
    if (!SEARCH_BY_LEN) buildSearchIndex();
    const terms = searchTokens(query);
    if (!terms.length) return '';
    let changed = false;
    const corrected = terms.map(t => {
      if (t.length < 5) return t;
      let best = null;
      let bestD = 3;
      const cands = typoCandidates(t);
      for (let c = 0; c < cands.length; c++) {
        const d = searchEditDistance(t, cands[c]);
        if (d < bestD) { bestD = d; best = cands[c]; }
      }
      if (best && bestD <= 2) { changed = true; return best; }
      return t;
    });
    return changed ? corrected.join(' ') : '';
  }

  function escapeHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function highlightTerms(text, terms) {
    let html = escapeHtml(text);
    if (!terms || !terms.length) return html;
    const safe = terms.filter(t => t.length > 1).map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
    if (!safe.length) return html;
    try {
      html = html.replace(new RegExp('(' + safe.join('|') + ')', 'gi'), '<mark>$1</mark>');
    } catch (e) { /* malformed pattern — return unhighlighted */ }
    return html;
  }

  function formatSearchDate(dateStr) {
    const d = new Date(String(dateStr) + 'T12:00:00');
    if (isNaN(d.getTime())) return String(dateStr || '');
    const days = ['Sunday','Monday','Tuesday','Wednesday','Thursday','Friday','Saturday'];
    const months = ['January','February','March','April','May','June','July','August','September','October','November','December'];
    return days[d.getDay()] + ', ' + months[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear();
  }

  function renderSearchResults(query) {
    const box = document.getElementById('search-results');
    const meta = document.getElementById('search-meta');
    if (!box) return;
    const now = () => (window.performance && performance.now) ? performance.now() : Date.now();
    const started = now();
    const phrase = String(query == null ? '' : query).trim();
    const { results, terms, total, truncated } = runSearch(phrase, { limit: 40, kind: SEARCH_KIND });
    const elapsed = ((now() - started) / 1000).toFixed(2);
    const browsing = !phrase && !!SEARCH_KIND;

    if (!phrase && !SEARCH_KIND) {
      if (meta) meta.textContent = '';
      box.innerHTML = '<div class="search-empty"><div class="big">Search Pembina Valley events, businesses and places</div>' +
        'Try a place (Winkler, Morden, Altona), a business (plumbing, auto repair, bakery), a category (hockey, market, music) or any keyword.</div>';
      return;
    }

    if (!total) {
      const fix = suggestCorrection(phrase);
      if (meta) meta.textContent = 'No results for \u201C' + phrase + '\u201D';
      let html = '<div class="search-empty"><div class="big">No results for \u201C' + escapeHtml(phrase) + '\u201D</div>';
      if (fix) {
        html += '<div>Did you mean <a href="#page-search" data-didyoumean="' + escapeHtml(fix).replace(/"/g, '&quot;') + '">' + escapeHtml(fix) + '</a>?</div>';
      }
      html += '<div style="margin-top:8px;">Check the spelling, or try a shorter word or a town name.</div></div>';
      box.innerHTML = html;
      return;
    }

    if (meta) {
      const noun = browsing ? (SEARCH_KIND === 'business' ? 'businesses' : 'events')
        : 'result' + (total === 1 ? '' : 's');
      meta.textContent = 'About ' + total + ' ' + noun +
        ' (' + elapsed + ' seconds)' + (truncated ? ' \u00b7 showing top ' + results.length : '');
    }

    box.innerHTML = results.map(r => {
      if (r.kind === 'business') return renderBusinessResult(r.biz, terms);
      const ev = r.ev;
      const title = highlightTerms(ev.title, terms);
      const metaLine = escapeHtml(formatSearchDate(ev.date)) +
        (ev.time ? ' \u00b7 ' + escapeHtml(ev.time) : '') +
        (ev.source ? ' \u00b7 ' + escapeHtml(ev.source) : '');
      const snippet = ev.description ? highlightTerms(ev.description, terms) : highlightTerms(ev.time, terms);
      const copyText = (ev.title + '\n' + (ev.time || '')).trim();
      return '<div class="result-item" data-category="' + escapeHtml(ev.category || 'community') + '">' +
        '<a class="result-title" href="' + escapeHtml(ev.link || '#') + '" target="_blank" rel="noopener">' + title + '</a>' +
        '<div class="result-meta">' + metaLine + '</div>' +
        (snippet ? '<div class="result-snippet">' + snippet + '</div>' : '') +
        '<div class="result-actions"><button class="copy-btn" data-copy="' + copyText.replace(/"/g, '&quot;') + '">Copy</button></div>' +
        '</div>';
    }).join('');
  }

  function formatPhone(p) {
    const d = String(p || '').replace(/\D/g, '');
    if (d.length === 10) return d.replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3');
    if (d.length === 11 && d.charAt(0) === '1') return d.slice(1).replace(/(\d{3})(\d{3})(\d{4})/, '$1-$2-$3');
    return String(p || '');
  }

  function streetAddress(biz) {
    let a = String(biz.address || '').trim();
    if (biz.town) {
      a = a.replace(new RegExp('\\b' + biz.town.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '\\b,?\\s*', 'i'), '');
    }
    a = a.replace(/,?\s*MB\s*R\d[A-Z]\s*\d[A-Z]\d\s*$/i, '');
    a = a.replace(/,?\s*Manitoba\s*$/i, '');
    return a.replace(/,?\s*$/, '').trim();
  }

  function renderBusinessResult(biz, terms) {
    const title = highlightTerms(biz.name, terms);
    const metaBits = [];
    if (biz.category) metaBits.push(escapeHtml(biz.category));
    if (biz.town) metaBits.push(escapeHtml(biz.town));
    const street = streetAddress(biz);
    if (street) metaBits.push(escapeHtml(street));
    const snippet = biz.description ? highlightTerms(biz.description, terms) : '';
    const contact = [];
    if (biz.phone) {
      contact.push('<a href="tel:' + escapeHtml(biz.phone) + '">' + escapeHtml(formatPhone(biz.phone)) + '</a>');
    }
    if (biz.email) {
      contact.push('<a href="mailto:' + escapeHtml(biz.email) + '">' + escapeHtml(biz.email) + '</a>');
    }
    if (biz.lat && biz.lng) {
      contact.push('<a href="https://www.google.com/maps/search/?api=1&query=' +
        encodeURIComponent(String(biz.lat) + ',' + String(biz.lng)) + '" target="_blank" rel="noopener">Directions</a>');
    }
    const copyText = (biz.name + '\n' + (biz.address || '') + (biz.phone ? '\n' + formatPhone(biz.phone) : '')).trim();
    return '<div class="result-item result-business" data-category="business">' +
      '<div class="result-kind">Business</div>' +
      '<div class="result-title">' + title + '</div>' +
      '<div class="result-meta">' + metaBits.join(' &middot; ') + '</div>' +
      (snippet ? '<div class="result-snippet">' + snippet + '</div>' : '') +
      (contact.length ? '<div class="result-contact">' + contact.join(' &middot; ') + '</div>' : '') +
      '<div class="result-actions"><button class="copy-btn" data-copy="' + copyText.replace(/"/g, '&quot;') + '">Copy</button></div>' +
      '</div>';
  }

  function renderSuggestions(query) {
    const box = document.getElementById('search-suggestions');
    const input = document.getElementById('search-input');
    if (!box || !input) return;
    const q = String(query == null ? '' : query).trim().toLowerCase();
    if (q.length < 2) {
      box.hidden = true;
      box.innerHTML = '';
      input.setAttribute('aria-expanded', 'false');
      return;
    }
    const seen = new Set();
    const picks = [];
    for (let i = 0; i < SEARCH_INDEX.length && picks.length < 40; i++) {
      const doc = SEARCH_INDEX[i];
      const candidates = [
        { text: doc.title, type: doc.kind === 'business' ? 'Business' : 'Event' },
        { text: doc.loc, type: 'Place' },
        { text: doc.cat, type: 'Category' }
      ];
      for (let c = 0; c < candidates.length; c++) {
        const s = String(candidates[c].text || '').trim();
        if (!s) continue;
        const key = s.toLowerCase();
        if (seen.has(key)) continue;
        if (key.indexOf(q) !== -1) {
          seen.add(key);
          picks.push({ text: s, type: candidates[c].type, at: key.indexOf(q) });
        }
      }
    }
    picks.sort((a, b) => a.at - b.at || a.text.length - b.text.length);
    const top = picks.slice(0, 8);
    if (!top.length) {
      box.hidden = true;
      box.innerHTML = '';
      input.setAttribute('aria-expanded', 'false');
      return;
    }
    box.innerHTML = top.map(p =>
      '<div class="suggest-item" role="option" data-suggest="' + escapeHtml(p.text).replace(/"/g, '&quot;') + '">' +
      '<span class="s-text">' + highlightTerms(p.text, [q]) + '</span>' +
      '<span class="s-type">' + escapeHtml(p.type) + '</span></div>'
    ).join('');
    box.hidden = false;
    input.setAttribute('aria-expanded', 'true');
  }

  function syncSearchUrl(query) {
    try {
      const url = new URL(window.location.href);
      if (query) url.searchParams.set('q', query);
      else url.searchParams.delete('q');
      window.history.replaceState({}, '', url.toString());
    } catch (e) { /* ignore */ }
  }

  let SEARCH_PAGE_READY = false;
  let SEARCH_KIND = '';

  function initSearchPage() {
    const input = document.getElementById('search-input');
    if (!input) return;
    if (!SEARCH_PAGE_READY) {
      SEARCH_PAGE_READY = true;
      let debounce = null;
      let activeSuggest = -1;

      input.addEventListener('input', () => {
        activeSuggest = -1;
        clearTimeout(debounce);
        debounce = setTimeout(() => {
          const q = input.value;
          SEARCH_KIND = '';
          renderSuggestions(q);
          renderSearchResults(q);
          syncSearchUrl(q);
        }, 120);
      });

      input.addEventListener('keydown', (e) => {
        const sug = document.getElementById('search-suggestions');
        const items = (sug && !sug.hidden) ? sug.querySelectorAll('.suggest-item') : [];
        if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          if (!items.length) return;
          e.preventDefault();
          activeSuggest += (e.key === 'ArrowDown' ? 1 : -1);
          if (activeSuggest < 0) activeSuggest = items.length - 1;
          if (activeSuggest >= items.length) activeSuggest = 0;
          items.forEach((el, i) => el.classList.toggle('active', i === activeSuggest));
          return;
        }
        if (e.key === 'Enter') {
          clearTimeout(debounce);
          if (activeSuggest >= 0 && items.length) {
            e.preventDefault();
            const el = items[activeSuggest];
            if (el) {
              input.value = el.dataset.suggest;
              activeSuggest = -1;
              renderSuggestions('');
              renderSearchResults(input.value);
              syncSearchUrl(input.value);
            }
            return;
          }
          const q = input.value.trim();
          renderSuggestions('');
          renderSearchResults(q);
          syncSearchUrl(q);
          input.blur();
          return;
        }
        if (e.key === 'Escape') {
          input.value = '';
          activeSuggest = -1;
          renderSuggestions('');
          renderSearchResults('');
          syncSearchUrl('');
        }
      });

      const clearBtn = document.getElementById('search-clear');
      if (clearBtn) clearBtn.addEventListener('click', () => {
        input.value = '';
        activeSuggest = -1;
        renderSuggestions('');
        renderSearchResults('');
        syncSearchUrl('');
        input.focus();
      });

      const sug = document.getElementById('search-suggestions');
      if (sug) sug.addEventListener('mousedown', (e) => {
        const item = e.target.closest('[data-suggest]');
        if (!item) return;
        e.preventDefault();
        input.value = item.dataset.suggest;
        activeSuggest = -1;
        renderSuggestions('');
        renderSearchResults(input.value);
        syncSearchUrl(input.value);
      });

      document.querySelectorAll('#page-search .search-chip').forEach(chip => {
        chip.addEventListener('click', () => {
          input.value = chip.dataset.q;
          SEARCH_KIND = chip.dataset.kind || '';
          document.querySelectorAll('#page-search .search-chip').forEach(c => c.classList.remove('active'));
          if (SEARCH_KIND) chip.classList.add('active');
          activeSuggest = -1;
          renderSuggestions('');
          renderSearchResults(chip.dataset.q);
          syncSearchUrl(chip.dataset.q);
          input.focus();
        });
      });

      const lucky = document.getElementById('search-lucky');
      if (lucky) lucky.addEventListener('click', () => {
        const today = new Date();
        today.setHours(0, 0, 0, 0);
        const upcoming = EVENTS.filter(ev => new Date(String(ev.date) + 'T12:00:00') >= today);
        if (!upcoming.length) return;
        const pick = upcoming[Math.floor(Math.random() * upcoming.length)];
        input.value = pick.title;
        activeSuggest = -1;
        renderSuggestions('');
        renderSearchResults(pick.title);
        syncSearchUrl(pick.title);
        const first = document.querySelector('#search-results .result-title');
        if (first) first.scrollIntoView({ behavior: 'smooth', block: 'center' });
      });

      document.addEventListener('click', (e) => {
        const fix = e.target.closest('[data-didyoumean]');
        if (!fix) return;
        e.preventDefault();
        input.value = fix.dataset.didyoumean;
        renderSuggestions('');
        renderSearchResults(input.value);
        syncSearchUrl(input.value);
      });
    }

    const params = new URLSearchParams(window.location.search);
    const q = params.get('q') || window._pendingSearchQuery || '';
    window._pendingSearchQuery = '';
    input.value = q;
    renderSuggestions('');
    renderSearchResults(q);
    try { input.focus({ preventScroll: true }); } catch (e) { input.focus(); }
  }

  function renderSearchBar() {
    // Add search input if not already present
    const nav = document.querySelector('.nav-inner');
    if (!nav || document.getElementById('event-search')) return;
    const searchHtml = '<input type="text" id="event-search" placeholder="Search events..." autocomplete="off" style="padding:8px 14px;border-radius:999px;border:1px solid rgba(255,255,255,0.15);background:rgba(255,255,255,0.05);color:#e2e8f0;font-size:0.85rem;outline:none;max-width:220px;">';
    nav.insertAdjacentHTML('beforeend', searchHtml);
    const searchInput = document.getElementById('event-search');
    searchInput.addEventListener('input', (e) => {
      window._searchQuery = e.target.value.toLowerCase();
      buildUpcoming();
      buildToday();
    });
  }

  // Town filter button delegation
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('button.town-btn');
    if (!btn) return;
    const town = btn.dataset.town;
    window._selectedTown = town;
    document.querySelectorAll('button.town-btn').forEach(item => {
      item.classList.toggle('active', item.dataset.town === town);
    });
    buildUpcoming();
  });

  // Search bar wiring
  function initSearch() {
    const searchInput = document.getElementById('event-search');
    if (searchInput) {
      searchInput.addEventListener('input', (e) => {
        window._searchQuery = e.target.value.toLowerCase().trim();
        buildUpcoming();
        buildToday();
      });
      // Google-style: Enter opens the full search page carrying the query.
      searchInput.addEventListener('keydown', (e) => {
        if (e.key !== 'Enter') return;
        const q = searchInput.value.trim();
        if (q) window._pendingSearchQuery = q;
        try { searchInput.blur(); } catch (err) { /* ignore */ }
        if (location.hash !== '#page-search') location.hash = '#page-search';
        try { activatePage('search'); } catch (err) { console.error(err); }
      });
    }
  }
  // Collapse the 7-day forecast. Phones start closed so Today's Events sit higher;
  // desktop starts open. A manual tap is remembered.
  const FORECAST_PREF_KEY = 'pve-forecast-open';

  function forecastStoredOpen() {
    try {
      const value = localStorage.getItem(FORECAST_PREF_KEY);
      if (value === '1') return true;
      if (value === '0') return false;
    } catch (e) {}
    return null;
  }

  function forecastWideScreen() {
    return window.matchMedia('(min-width: 641px)').matches;
  }

  function applyForecastOpen(open) {
    const panel = document.getElementById('forecast-panel');
    const btn = document.getElementById('forecast-toggle');
    if (!panel || !btn) return;
    panel.classList.toggle('is-open', open);
    panel.classList.toggle('is-closed', !open);
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    const mark = btn.querySelector('.forecast-toggle-mark');
    const label = btn.querySelector('.forecast-toggle-label');
    if (mark) mark.textContent = open ? '▾' : '▸';
    if (label) label.textContent = open ? 'Hide 7-Day Forecast' : '7-Day Forecast';
  }

  function initForecastToggle() {
    const btn = document.getElementById('forecast-toggle');
    if (!btn || btn.dataset.bound === '1') return;
    btn.dataset.bound = '1';
    const stored = forecastStoredOpen();
    applyForecastOpen(stored === null ? forecastWideScreen() : stored);
    btn.addEventListener('click', () => {
      const open = btn.getAttribute('aria-expanded') !== 'true';
      applyForecastOpen(open);
      try { localStorage.setItem(FORECAST_PREF_KEY, open ? '1' : '0'); } catch (e) {}
    });
    const mq = window.matchMedia('(min-width: 641px)');
    const onChange = () => {
      if (forecastStoredOpen() !== null) return;
      applyForecastOpen(mq.matches);
    };
    if (mq.addEventListener) mq.addEventListener('change', onChange);
    else if (mq.addListener) mq.addListener(onChange);
  }

const initPage = () => {
    initForecastToggle();
    initSearch();
    try {
      const page = (location.hash || '#home').replace('#page-', '').replace('#', '') || 'home';
      activatePage(page);
    } catch (e) {
      console.error('initPage error', e);
      const el = document.getElementById('page-home');
      if (el) el.classList.add('active');
    }

    // Wire "Back to Calendar" button on Activities page
    const backBtn = document.getElementById('back-to-calendar');
    if (backBtn) {
      backBtn.addEventListener('click', () => {
        activatePage('calendar');
      });
    }
  };

  async function loadEvents() {
    try {
      const res = await fetch('/events.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('events.json HTTP ' + res.status);
      const data = await res.json();
      const raw = data.events || data;
      if (!Array.isArray(raw)) throw new Error('events.json not an array');
      EVENTS = raw.map(e => ({
        date: e.date,
        title: e.title,
        time: e.time || '',
        category: e.category || 'community',
        link: e.link || '#',
        description: e.description || '',
        location: e.location || '',
        town: e.town || '',
        source: e.source || ''
      }));
      console.log('Loaded ' + EVENTS.length + ' events from events.json');
      updateLastUpdated();
    } catch (err) {
      console.warn('events.json load failed, using fallback:', err);
    }
  }

  async function loadBusinesses() {
    try {
      const res = await fetch('/businesses.json', { cache: 'no-store' });
      if (!res.ok) throw new Error('businesses.json HTTP ' + res.status);
      const raw = await res.json();
      if (!Array.isArray(raw)) throw new Error('businesses.json not an array');
      BUSINESSES = raw.map(b => ({
        name: b.name || '',
        category: b.category || '',
        town: b.town || '',
        address: b.address || '',
        phone: b.phone || '',
        email: b.email || '',
        description: b.description || '',
        lat: b.lat || '',
        lng: b.lng || '',
        source: b.source || ''
      }));
      console.log('Loaded ' + BUSINESSES.length + ' businesses from businesses.json');
      if (SEARCH_INDEX) buildSearchIndex();
    } catch (err) {
      console.warn('businesses.json load failed:', err);
    }
  }
  window.addEventListener('hashchange', initPage);

  function updateLastUpdated() {
    const el = document.getElementById('last-updated');
    if (!el) return;
    const now = new Date();
    const hh = String(now.getHours()).padStart(2,'0');
    const mm = String(now.getMinutes()).padStart(2,'0');
    el.textContent = 'Last updated ' + hh + ':' + mm;
  }

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => {
      loadEvents().then(loadBusinesses).then(initPage).catch(err => { console.error('data load failed, using fallback', err); initPage(); });
    });
  } else {
    loadEvents().then(loadBusinesses).then(initPage).catch(err => { console.error('data load failed, using fallback', err); initPage(); });
  }

  const WEATHER_IMAGES = {
    clear: 'weather-media/day_frame.jpg',
    cloudy: 'weather-media/day_frame.jpg',
    rain: 'weather-media/rain_frame.jpg',
    night: 'weather-media/night_frame.jpg',
    fallback: 'weather-media/day_frame.jpg'
  };

  // Every clip the hero may request. Missing seasonal files fall back to a
  // clip that is actually in weather-media/, so the video never 404s.
  const WEATHER_MEDIA_FILES = {
    winter: 'winter.mp4',
    winter_night: 'winter_night.mp4',
    winter_midnight: 'winter_midnight.mp4',
    winter_rain_dark: 'winter_rain_dark.mp4',
    spring: 'spring.mp4',
    spring_night: 'night.mp4',
    spring_midnight: 'night.mp4',
    spring_rain_dark: 'spring_rain_dark.mp4',
    summer: 'summer.mp4',
    summer_night: 'summer_night.mp4',
    summer_midnight: 'summer_midnight.mp4',
    summer_rain_dark: 'rain.mp4',
    autumn: 'autumn.mp4',
    autumn_night: 'autumn_night.mp4',
    autumn_midnight: 'autumn_midnight.mp4',
    autumn_rain_dark: 'autumn_rain_dark.mp4',
    rain: 'rain.mp4',
    snow: 'snow.mp4',
    storm: 'storm.mp4',
    fog: 'fog.mp4',
    cloudy: 'cloudy.mp4',
    day: 'day.mp4',
    night: 'night.mp4'
  };

  const WEATHER_MEDIA_VERSION = '1798249001';
  let lastWeatherContext = { isDay: true, hour: 12, month: 11, sunrise: '', sunset: '' };

  function manitobaNowParts(date) {
    const when = date || new Date();
    try {
      const parts = new Intl.DateTimeFormat('en-CA', {
        timeZone: 'America/Winnipeg',
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        hourCycle: 'h23'
      }).formatToParts(when);
      const pick = (type) => (parts.find((part) => part.type === type) || {}).value;
      return {
        year: Number(pick('year')),
        month: Number(pick('month')) - 1,
        day: Number(pick('day')),
        hour: Number(pick('hour'))
      };
    } catch (err) {
      return {
        year: when.getUTCFullYear(),
        month: when.getUTCMonth(),
        day: when.getUTCDate(),
        hour: (when.getUTCHours() + 19) % 24
      };
    }
  }

  function weatherKind(code) {
    const value = Number(code);
    if (value >= 95 && value <= 99) return 'storm';
    if ((value >= 71 && value <= 77) || value === 85 || value === 86) return 'snow';
    if ((value >= 51 && value <= 67) || (value >= 80 && value <= 82)) return 'rain';
    if (value === 45 || value === 48) return 'fog';
    if (value >= 1 && value <= 3) return 'cloudy';
    return 'clear';
  }

  function seasonPrefix(month) {
    if (month === 11 || month === 0 || month === 1) return 'winter';
    if (month >= 2 && month <= 4) return 'spring';
    if (month >= 5 && month <= 7) return 'summer';
    return 'autumn';
  }

  function weatherMediaFile(code, context) {
    const ctx = context || lastWeatherContext;
    const kind = weatherKind(code);
    const season = seasonPrefix(ctx.month);
    const isNight = ctx.isDay === false;
    const midnight = isNight && (ctx.hour >= 23 || ctx.hour < 4);
    let key = season;
    if (kind === 'storm') key = 'storm';
    else if (kind === 'snow') key = 'snow';
    else if (kind === 'rain') key = isNight ? season + '_rain_dark' : 'rain';
    else if (kind === 'fog') key = 'fog';
    else if (kind === 'cloudy') key = 'cloudy';
    else if (midnight) key = season + '_midnight';
    else if (isNight) key = season + '_night';
    return WEATHER_MEDIA_FILES[key] || WEATHER_MEDIA_FILES.day;
  }

  function weatherMediaSrc(code, context) {
    return 'weather-media/' + weatherMediaFile(code, context) + '?v=' + WEATHER_MEDIA_VERSION;
  }

  function isDayFromSun(currentTime, sunrise, sunset) {
    if (!currentTime || !sunrise || !sunset) return null;
    return currentTime >= sunrise && currentTime < sunset;
  }

  function pickWeatherImage(code, temp, context) {
    const ctx = context || lastWeatherContext;
    const kind = weatherKind(code);
    if (kind === 'rain' || kind === 'storm' || kind === 'snow') return WEATHER_IMAGES.rain;
    if (ctx.isDay === false) return WEATHER_IMAGES.night;
    if (kind === 'clear') return WEATHER_IMAGES.clear;
    return WEATHER_IMAGES.cloudy;
  }

  let weatherCache = null;
  let weatherCacheTime = 0;
  const WEATHER_CACHE_TTL = 10 * 60 * 1000; // 10 minutes

  async function loadWeather() {
    const heroCond = document.getElementById('heroCondition');
    const tempEls = () => document.querySelectorAll('#temp, #temp2, #heroTemp');
    const condEls = () => document.querySelectorAll('#condition, #condition2, #heroCondition');
    const locEls = () => document.querySelectorAll('#location, #location2, #heroLocation');
    const updEls = () => document.querySelectorAll('#updated, #updated2');

    const apply = (temp, cond, loc, upd, feels) => {
      tempEls().forEach(el => el.textContent = temp);
      condEls().forEach(el => el.textContent = cond);
      locEls().forEach(el => el.textContent = loc);
      updEls().forEach(el => el.textContent = upd);
      const feelsEl = document.getElementById('heroFeels');
      if (feelsEl) feelsEl.textContent = feels || '';
    };

    const fallback = (code) => {
      apply('--°', 'Weather unavailable', 'Pembina Valley', '', '');
      updateActivities(15, 10, 3);
      updateWeatherPlan(15, 3);
      setWeatherVideo(3, 15);
      setWeatherFx(3);
      if (heroCond) heroCond.textContent = 'Weather unavailable';
      const imgSrc = pickWeatherImage(code || 3, 15);
      const heroImg = document.getElementById('heroWeatherImage');
      if (!heroImg) {
        const img = document.createElement('img');
        img.id = 'heroWeatherImage';
        img.alt = 'Weather';
        img.setAttribute('style', 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:0;opacity:0.85;transition:opacity 0.6s ease;');
        const scene = document.getElementById('weatherScene');
        const video = document.getElementById('heroWeatherVideo');
        if (scene && video) scene.insertBefore(img, video);
      }
      const targetImg = document.getElementById('heroWeatherImage');
      if (targetImg) {
        targetImg.src = imgSrc;
        targetImg.style.opacity = '1';
      }
    };

    // Guaranteed fallback after 5 seconds regardless of network state
    const fallbackTimer = setTimeout(() => fallback(3), 5000);

    const renderWeatherPayload = (data, stamp) => {
      const current = normalizeCurrent(data);
      const daily = normalizeDaily(data.daily);
      lastWeatherContext = weatherContextFrom(current, daily);
      const feels = current.apparent != null ? 'Feels like ' + Math.round(current.apparent) + '°' : '';
      const wind = current.wind != null ? ' · Wind: ' + current.wind + ' km/h' : '';
      apply(
        Math.round(current.temperature) + '°',
        weatherLabel(current.code) + wind,
        'Pembina Valley',
        'Updated: ' + new Date(stamp).toLocaleTimeString(),
        feels
      );
      updateActivities(current.temperature, current.wind, current.code, todaySummary(daily));
      updateWeatherPlan(current.temperature, current.code);
      if (daily) renderWeekly(daily);
      setWeatherVideo(current.code, current.temperature);
      setWeatherFx(current.code);
    };

    try {
      // Use cached weather data if available and fresh
      if (weatherCache && (Date.now() - weatherCacheTime) < WEATHER_CACHE_TTL) {
        console.log('Using cached weather data');
        renderWeatherPayload(weatherCache, weatherCacheTime);
        return;
      }

      const lat = 49.1833;
      const lon = -97.9339;
      const url = 'https://api.open-meteo.com/v1/forecast?latitude=' + lat + '&longitude=' + lon
        + '&current=temperature_2m,apparent_temperature,relative_humidity_2m,is_day,precipitation,weather_code,cloud_cover,wind_speed_10m,wind_direction_10m'
        + '&daily=weather_code,temperature_2m_max,temperature_2m_min,apparent_temperature_max,apparent_temperature_min,precipitation_sum,wind_speed_10m_max,sunrise,sunset'
        + '&timezone=America%2FWinnipeg&forecast_days=7';
      const controller = new AbortController();
      const timeoutId = setTimeout(() => controller.abort(), 8000);
      const res = await fetch(url, { signal: controller.signal });
      clearTimeout(timeoutId);
      clearTimeout(fallbackTimer);
      const data = await res.json();
      
      // Cache successful response
      weatherCache = data;
      weatherCacheTime = Date.now();
      renderWeatherPayload(data, weatherCacheTime);
    } catch (e) {
      clearTimeout(fallbackTimer);
      console.warn('Weather fallback triggered:', e);
      fallback(3);
    }
  }

  function weatherLabel(code) {
    const value = Number(code);
    if (value === 0) return 'Clear sky';
    if (value === 1) return 'Mainly clear';
    if (value === 2) return 'Partly cloudy';
    if (value === 3) return 'Overcast';
    if (value === 45) return 'Fog';
    if (value === 48) return 'Rime fog';
    if (value >= 51 && value <= 55) return 'Drizzle';
    if (value === 56 || value === 57) return 'Freezing drizzle';
    if (value === 61) return 'Slight rain';
    if (value === 63) return 'Rain';
    if (value === 65) return 'Heavy rain';
    if (value === 66 || value === 67) return 'Freezing rain';
    if (value === 71) return 'Slight snow';
    if (value === 73) return 'Snow';
    if (value === 75) return 'Heavy snow';
    if (value === 77) return 'Snow grains';
    if (value >= 80 && value <= 82) return 'Rain showers';
    if (value === 85 || value === 86) return 'Snow showers';
    if (value === 95) return 'Thunderstorm';
    if (value === 96 || value === 99) return 'Thunderstorm with hail';
    return 'Weather';
  }

  function normalizeCurrent(data) {
    const current = data && data.current ? data.current : null;
    const legacy = data && data.current_weather ? data.current_weather : null;
    const src = current || legacy || {};
    const temperature = current ? current.temperature_2m : src.temperature;
    const code = current ? current.weather_code : src.weathercode;
    const wind = current ? current.wind_speed_10m : src.windspeed;
    const apparent = current && typeof current.apparent_temperature === 'number' ? current.apparent_temperature : null;
    let isDay = null;
    if (current && (current.is_day === 0 || current.is_day === 1)) isDay = current.is_day === 1;
    else if (legacy && (legacy.is_day === 0 || legacy.is_day === 1)) isDay = legacy.is_day === 1;
    return {
      temperature: typeof temperature === 'number' ? temperature : 0,
      code: typeof code === 'number' ? code : 3,
      wind: typeof wind === 'number' ? wind : 0,
      apparent: apparent,
      isDay: isDay,
      time: src.time || ''
    };
  }

  function normalizeDaily(daily) {
    if (!daily || !daily.time) return daily;
    return {
      time: daily.time,
      weathercode: daily.weather_code || daily.weathercode,
      temperature_2m_max: daily.temperature_2m_max,
      temperature_2m_min: daily.temperature_2m_min,
      precipitation_sum: daily.precipitation_sum,
      windspeed_10m_max: daily.wind_speed_10m_max || daily.windspeed_10m_max,
      sunrise: daily.sunrise,
      sunset: daily.sunset
    };
  }

  function weatherContextFrom(current, daily) {
    const parts = manitobaNowParts();
    if (current && current.time && current.time.length >= 13) {
      const hour = Number(current.time.slice(11, 13));
      if (!Number.isNaN(hour)) parts.hour = hour;
      const month = Number(current.time.slice(5, 7)) - 1;
      if (!Number.isNaN(month)) parts.month = month;
    }
    let isDay = current && typeof current.isDay === 'boolean' ? current.isDay : null;
    const sunrise = daily && daily.sunrise ? daily.sunrise[0] : '';
    const sunset = daily && daily.sunset ? daily.sunset[0] : '';
    if (isDay == null) {
      const fromSun = isDayFromSun(current && current.time, sunrise, sunset);
      if (fromSun != null) isDay = fromSun;
    }
    if (isDay == null) isDay = parts.hour >= 7 && parts.hour < 18;
    return {
      isDay: isDay,
      hour: parts.hour,
      month: parts.month,
      sunrise: sunrise,
      sunset: sunset
    };
  }

  function ensureWeatherContext() {
    if (lastWeatherContext && lastWeatherContext.sunrise) return lastWeatherContext;
    const parts = manitobaNowParts();
    lastWeatherContext = {
      isDay: parts.hour >= 8 && parts.hour < 17,
      hour: parts.hour,
      month: parts.month,
      sunrise: lastWeatherContext.sunrise || '',
      sunset: lastWeatherContext.sunset || ''
    };
    return lastWeatherContext;
  }

  function setWeatherVideo(code, temp) {
    const video = document.getElementById('heroWeatherVideo');
    if (!video) return;
    const src = weatherMediaSrc(code, ensureWeatherContext());
    const currentSrc = video.src ? video.src.split('/').pop() : '';
    if (currentSrc && currentSrc.endsWith(src.split('/').pop())) return;
    video.style.transition = 'opacity 0.6s ease';
    video.style.opacity = '0';
    setTimeout(() => {
      video.src = src;
      video.load();
      const playPromise = video.play();
      if (playPromise !== undefined) {
        playPromise.then(() => {
          video.style.opacity = '1';
        }).catch(() => {
          video.style.opacity = '0';
          const overlay = document.getElementById('heroWeatherOverlay');
          if (overlay) overlay.style.opacity = '1';
        });
      }
      video.addEventListener('error', () => {
        const img = document.getElementById('heroWeatherImage');
        if (!img) {
          const fallbackImg = document.createElement('img');
          fallbackImg.id = 'heroWeatherImage';
          fallbackImg.alt = 'Weather';
          fallbackImg.src = 'weather-media/day_frame.jpg';
          fallbackImg.setAttribute('style', 'position:absolute;inset:0;width:100%;height:100%;object-fit:cover;z-index:0;opacity:0.85;transition:opacity 0.6s ease;');
          const scene = document.getElementById('weatherScene');
          if (scene) scene.insertBefore(fallbackImg, video);
        } else {
          img.style.opacity = '1';
        }
        video.style.opacity = '0';
        const overlay = document.getElementById('heroWeatherOverlay');
        if (overlay) overlay.style.opacity = '1';
      }, { once: true });
    }, 600);
  }

  // Build the animated weather-effects layer for the hero (storm / snow / rain).
  function setWeatherFx(code) {
    const fx = document.getElementById('weatherFx');
    if (!fx) return;
    fx.innerHTML = '';
    const kind = weatherKind(code);
    const isStorm = kind === 'storm';
    const isSnow = kind === 'snow';
    const isRain = kind === 'rain';
    const isFog = kind === 'fog';
    const isCloudy = kind === 'cloudy';
    if (isStorm) {
      for (let i = 0; i < 3; i++) {
        const c = document.createElement('div');
        c.className = 'fx-cloud';
        c.setAttribute('style', 'left:' + (-12 + i * 32) + '%;top:' + (-18 + i * 7) + 'px;width:' + (160 + i * 34) + 'px;height:' + (58 + i * 10) + 'px;animation-delay:' + (i * 1.4) + 's;');
        fx.appendChild(c);
      }
      const flash = document.createElement('div');
      flash.className = 'fx-flash';
      fx.appendChild(flash);
      const glow = document.createElement('div');
      glow.className = 'fx-bolt-glow';
      fx.appendChild(glow);
      const bolt = document.createElement('div');
      bolt.className = 'fx-lightning';
      fx.appendChild(bolt);
      const bolt2 = document.createElement('div');
      bolt2.className = 'fx-lightning';
      bolt2.setAttribute('style', 'left:32%;top:24%;transform:scale(0.72) scaleX(-1);animation-delay:2.7s;');
      fx.appendChild(bolt2);
      for (let i = 0; i < 90; i++) {
        const d = document.createElement('div');
        d.className = 'fx-rain-drop';
        d.setAttribute('style', 'left:' + (Math.random() * 104) + '%;animation-duration:' + (0.55 + Math.random() * 0.5) + 's;animation-delay:' + (Math.random() * 1.4) + 's;');
        fx.appendChild(d);
      }
      const gust = document.createElement('div');
      gust.className = 'fx-gust';
      fx.appendChild(gust);
    } else if (isSnow) {
      for (let i = 0; i < 2; i++) {
        const c = document.createElement('div');
        c.className = 'fx-cloud fx-cloud-snow';
        c.setAttribute('style', 'left:' + (6 + i * 40) + '%;top:' + (-12 + i * 9) + 'px;width:' + (150 + i * 34) + 'px;height:' + (48 + i * 9) + 'px;animation-delay:' + (i * 1.9) + 's;');
        fx.appendChild(c);
      }
      for (let i = 0; i < 60; i++) {
        const f = document.createElement('div');
        f.className = 'fx-flake';
        const size = 5 + Math.random() * 17;
        f.setAttribute('style', 'left:' + (Math.random() * 100) + '%;width:' + size.toFixed(0) + 'px;height:' + size.toFixed(0) + 'px;animation-duration:' + (4.5 + Math.random() * 5.5) + 's;animation-delay:' + (Math.random() * 6) + 's;--sway:' + (Math.random() * 130 - 65).toFixed(0) + 'px;');
        fx.appendChild(f);
      }
      const ground = document.createElement('div');
      ground.className = 'fx-snowground';
      fx.appendChild(ground);
    } else if (isRain) {
      for (let i = 0; i < 26; i++) {
        const d = document.createElement('div');
        d.className = 'fx-rain-drop fx-rain-soft';
        d.setAttribute('style', 'left:' + (Math.random() * 104) + '%;animation-duration:' + (0.85 + Math.random() * 0.6) + 's;animation-delay:' + (Math.random() * 1.4) + 's;');
        fx.appendChild(d);
      }
    } else if (isFog || isCloudy) {
      const clouds = isFog ? 4 : 3;
      for (let i = 0; i < clouds; i++) {
        const c = document.createElement('div');
        c.className = isFog ? 'fx-cloud fx-cloud-snow' : 'fx-cloud';
        c.setAttribute('style', 'left:' + (-8 + i * 28) + '%;top:' + (-14 + i * 8) + 'px;width:' + (150 + i * 28) + 'px;height:' + (50 + i * 8) + 'px;animation-delay:' + (i * 1.5) + 's;opacity:' + (isFog ? '0.85' : '0.7') + ';');
        fx.appendChild(c);
      }
    }
  }

  function weatherIconHTML(code) {
    const kind = weatherKind(code);
    if (kind === 'clear') {
      return '<div class="wi wi-clear"></div>';
    } else if (kind === 'cloudy' || kind === 'fog') {
      return '<div class="wi wi-partly-cloudy"></div>';
    } else if (kind === 'rain' || kind === 'storm') {
      return '<div class="wi wi-rain"></div>';
    } else {
      return '<div class="wi wi-snow"></div>';
    }
  }

  function drawWeatherIcon(wrapId, code) {
    const wrap = document.getElementById(wrapId);
    if (!wrap) return;
    const scene = document.getElementById('weatherScene');
    if (!scene) return;
    scene.setAttribute('style', 'position:relative;width:100%;height:100%;border-radius:24px;overflow:hidden;background:radial-gradient(ellipse at 30% 20%, rgba(245,158,11,0.35) 0%, transparent 55%), radial-gradient(ellipse at 80% 30%, rgba(148,163,184,0.35) 0%, transparent 55%), linear-gradient(160deg, #0b1020 0%, #0f172a 45%, #1e293b 100%);animation:weatherSceneShift 14s ease-in-out infinite;perspective:800px;');
    const icon = document.createElement('div');
    icon.setAttribute('style', 'position:relative;width:100%;height:100%;transform-style:preserve-3d;');
    if (code === 0) {
      const sun = document.createElement('div');
      sun.className = 'sun';
      sun.setAttribute('style', 'position:absolute;top:18px;left:22px;width:54px;height:54px;border-radius:50%;background:radial-gradient(circle at 30% 30%, #fff7d6, #f59e0b);box-shadow:0 0 28px rgba(245,158,11,0.55), 0 0 70px rgba(245,158,11,0.25);animation:sunPulse 2.4s ease-in-out infinite;transform:translateZ(20px);');
      const ray = document.createElement('div');
      ray.className = 'sun-ray';
      ray.setAttribute('style', 'position:absolute;top:18px;left:22px;width:54px;height:54px;border-radius:50%;border:3px solid rgba(251,191,36,0.55);animation:sunPulse 2.4s ease-in-out infinite;transform:translateZ(10px);');
      icon.appendChild(sun);
      icon.appendChild(ray);
    } else if (code <= 3) {
      const sun = document.createElement('div');
      sun.className = 'sun';
      sun.setAttribute('style', 'position:absolute;top:18px;left:22px;width:54px;height:54px;border-radius:50%;background:radial-gradient(circle at 30% 30%, #fff7d6, #f59e0b);box-shadow:0 0 28px rgba(245,158,11,0.55), 0 0 70px rgba(245,158,11,0.25);animation:sunPulse 2.4s ease-in-out infinite;transform:translateZ(20px);');
      const ray = document.createElement('div');
      ray.className = 'sun-ray';
      ray.setAttribute('style', 'position:absolute;top:18px;left:22px;width:54px;height:54px;border-radius:50%;border:3px solid rgba(251,191,36,0.55);animation:sunPulse 2.4s ease-in-out infinite;transform:translateZ(10px);');
      const cloud = document.createElement('div');
      cloud.className = 'cloud';
      cloud.setAttribute('style', 'position:absolute;bottom:26px;right:18px;width:78px;height:32px;background:rgba(226,232,240,0.92);border-radius:999px;box-shadow:0 18px 30px rgba(15,23,42,0.45);animation:cloudDrift 5.5s ease-in-out infinite;transform:translateZ(12px);');
      icon.appendChild(sun);
      icon.appendChild(ray);
      icon.appendChild(cloud);
    } else if (code <= 67) {
      const cloud = document.createElement('div');
      cloud.className = 'cloud';
      cloud.setAttribute('style', 'position:absolute;bottom:26px;right:18px;width:78px;height:32px;background:rgba(226,232,240,0.92);border-radius:999px;box-shadow:0 18px 30px rgba(15,23,42,0.45);animation:cloudDrift 5.5s ease-in-out infinite;transform:translateZ(12px);');
      icon.appendChild(cloud);
      const rain = document.createElement('div');
      rain.className = 'rain';
      rain.setAttribute('style', 'position:absolute;top:10px;left:18px;width:90px;height:80px;');
      for (let i = 0; i < 8; i++) {
        const drop = document.createElement('div');
        drop.className = 'rain-drop';
        drop.setAttribute('style', 'position:absolute;width:3px;height:10px;border-radius:999px;background:linear-gradient(180deg, rgba(125,211,252,0.9), rgba(37,99,235,0.7));left:' + (10 + i * 9) + 'px;animation:rainFall 1.1s linear infinite;animation-delay:' + (i * 0.18) + 's;');
        rain.appendChild(drop);
      }
      icon.appendChild(rain);
    } else {
      const cloud = document.createElement('div');
      cloud.className = 'cloud';
      cloud.setAttribute('style', 'position:absolute;bottom:26px;right:18px;width:78px;height:32px;background:rgba(226,232,240,0.92);border-radius:999px;box-shadow:0 18px 30px rgba(15,23,42,0.45);animation:cloudDrift 5.5s ease-in-out infinite;transform:translateZ(12px);');
      icon.appendChild(cloud);
      const snow = document.createElement('div');
      snow.className = 'snow';
      snow.setAttribute('style', 'position:absolute;top:10px;left:18px;width:90px;height:80px;');
      const flakes = ['❄', '❅', '❆'];
      for (let i = 0; i < 6; i++) {
        const flake = document.createElement('div');
        flake.className = 'snowflake';
        flake.setAttribute('style', 'position:absolute;color:#e2e8f0;font-size:12px;left:' + (14 + i * 11) + 'px;animation:snowFall 2.4s linear infinite;animation-delay:' + (i * 0.35) + 's;');
        flake.textContent = flakes[i % flakes.length];
        snow.appendChild(flake);
      }
      icon.appendChild(snow);
    }
    scene.innerHTML = '';
    scene.appendChild(icon);
  }

  // Build today's day-level summary from Open-Meteo daily arrays (index 0 = today).
  function todaySummary(daily) {
    if (!daily || !daily.time || !daily.time.length) return null;
    const num = (arr, i, dflt) => (Array.isArray(arr) && typeof arr[i] === 'number') ? arr[i] : dflt;
    return {
      tmax: num(daily.temperature_2m_max, 0, null),
      tmin: num(daily.temperature_2m_min, 0, null),
      precip: num(daily.precipitation_sum, 0, 0),
      code: num(daily.weathercode, 0, 0),
      windmax: num(daily.windspeed_10m_max, 0, null),
    };
  }

  function updateActivities(temp, wind, code, today) {
    const box = document.getElementById('activities');
    if (!box) return;

    // Prefer the day's forecast over the current instant, so an 8 AM reading
    // does not hide a warm afternoon. Fall back to current conditions when
    // daily data is unavailable.
    const tmax = (today && today.tmax != null) ? today.tmax : temp;
    const tmin = (today && today.tmin != null) ? today.tmin : temp;
    const precip = (today && today.precip != null) ? today.precip : 0;
    const dayCode = (today && today.code != null) ? today.code : code;
    const windMax = (today && today.windmax != null) ? today.windmax : wind;

    // Day-level weather shape
    const wetAllDay = precip >= 5;                                  // real accumulation
    const stormCode = dayCode >= 51 && dayCode <= 99;               // rain/snow/showers/thunder
    const anyWet = precip >= 1 || stormCode;
    const warmDay = tmax >= 20;
    const mildDay = tmax >= 12;
    const coldDay = tmax < 8;
    const windyDay = windMax > 35;

    // --- Outdoor: matched to the day's own weather ---
    let outdoor;
    if (wetAllDay) {
      outdoor = {
        name: 'Outdoor — window watch',
        desc: `Wet day (${precip.toFixed(0)} mm expected) — keep outdoor plans short and take the first dry gap for a walk or errands.`
      };
    } else if (anyWet) {
      outdoor = {
        name: 'Outdoor — fit it around showers',
        desc: `Showers around (${precip.toFixed(1)} mm) — go out in the dry stretch; a park loop or errand run still works today.`
      };
    } else if (coldDay || windyDay) {
      outdoor = {
        name: 'Outdoor — bundle-up loop',
        desc: `Cold or breezy (high ${Math.round(tmax)}°C${windyDay ? ', windy' : ''}) — a brisk 30–60 min loop works if you layer up. Not a full-day option today.`
      };
    } else if (warmDay) {
      outdoor = {
        name: 'Outdoor — full day out',
        desc: `Warm day ahead (high ${Math.round(tmax)}°C, low ${Math.round(tmin)}°C) — build the whole day around it: trail ride or hike, a lake or park stop, picnic lunch, then a golden-hour walk.`
      };
    } else if (mildDay) {
      outdoor = {
        name: 'Outdoor — day trip',
        desc: `Mild day (high ${Math.round(tmax)}°C) — pick a nearby town or trail, walk the main street, eat lunch out, wander back the long way.`
      };
    } else {
      outdoor = {
        name: 'Outdoor — short outing',
        desc: `Cool day (high ${Math.round(tmax)}°C) — a single well-timed outing, then back inside.`
      };
    }

    // --- Indoor: matched to the day's own weather ---
    let indoor;
    if (wetAllDay || stormCode) {
      indoor = {
        name: 'Indoor — full project day',
        desc: 'A wet day outside is the best day inside: a workshop build, a bake-and-freeze session, or deep study with a proper midday break.'
      };
    } else if (coldDay || windyDay) {
      indoor = {
        name: 'Indoor — full focus day',
        desc: `Cold or windy (high ${Math.round(tmax)}°C) — commit the day indoors: library or museum morning, hobby project afternoon, meal prep in the evening.`
      };
    } else {
      indoor = {
        name: 'Indoor — half-day backup',
        desc: 'The day is usable outside, so keep this short: an hour of study, filing, or a small repair if plans change.'
      };
    }

    // The day's weather decides which one leads.
    const outdoorLeads = !anyWet && !coldDay && !windyDay;
    const primary = outdoorLeads ? outdoor : indoor;
    const secondary = outdoorLeads ? indoor : outdoor;

    box.innerHTML = `
      <div class="activity highlighted">
        <div class="name">${primary.name}</div>
        <div class="desc">${primary.desc}</div>
      </div>
      <div class="activity">
        <div class="name">${secondary.name}</div>
        <div class="desc">${secondary.desc}</div>
      </div>
    `;
  }

  function updateWeatherPlan(temp, code) {
    const box = document.getElementById('weatherPlan');
    if (!box) return;
    const items = [];
    if (code === 0 && temp >= 20) items.push({ name: 'Morning garden or walk', desc: 'Clear and warm — start outside while it’s fresh.' });
    else if (code <= 3) items.push({ name: 'Flexible plan', desc: 'Clouds but usable — keep outdoor options open.' });
    else if (code <= 67) items.push({ name: 'Indoor focus', desc: 'Rain likely — study, prep lessons, or organize files.' });
    else items.push({ name: 'Indoor focus', desc: 'Keep warm and use the time for focused work.' });
    if (temp >= 18 && code < 50) items.push({ name: 'Sunset break', desc: 'Temperature holds — step out for fresh air in the evening.' });
    box.innerHTML = items.map(i => `<div class="activity"><div class="name">${i.name}</div><div class="desc">${i.desc}</div></div>`).join('');
  }

  function renderWeekly(daily) {
    const days = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];
    const months = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
    const targets = [document.getElementById('weather-forecast')].filter(Boolean);
    if (!targets.length) return;
    if (!daily || !daily.time || !daily.time.length) {
      targets.forEach(el => el.innerHTML = '<div class="muted">Weekly forecast unavailable</div>');
      return;
    }

    const count = Math.min(7, daily.time.length);
    targets.forEach(el => {
      el.innerHTML = '';
      el.setAttribute('style', 'display:block;width:100%;max-width:100%;overflow:hidden;');
      const wrap = document.createElement('div');
      wrap.setAttribute('style', 'display:block;width:100%;max-width:100%;overflow:hidden;');
      const row = document.createElement('div');
      row.className = 'forecast-row-inline';
      row.setAttribute('style', 'display:grid;grid-template-columns:repeat(auto-fit,minmax(96px,1fr));gap:8px;width:100%;max-width:100%;');
      wrap.appendChild(row);
      el.appendChild(wrap);

      for (let i = 0; i < count; i++) {
        const parts = String(daily.time[i] || '').split('-');
        const date = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
        const dayName = days[date.getDay()];
        const monthName = months[date.getMonth()];
        const dayNum = date.getDate();
        const maxT = daily.temperature_2m_max ? Math.round(daily.temperature_2m_max[i]) : '--';
        const minT = daily.temperature_2m_min ? Math.round(daily.temperature_2m_min[i]) : '--';
        const precip = daily.precipitation_sum ? Number(daily.precipitation_sum[i]).toFixed(1) : '0.0';
        const precipText = precip;
        const codes = daily.weathercode || daily.weather_code || [];
        const condition = weatherLabel(codes[i]);
        const barWidth = Math.min(100, Math.max(20, (maxT - minT) * 12));

        const card = document.createElement('div');
        card.className = 'forecast-card-inline';
        card.setAttribute('data-weather-code', (daily.weathercode || daily.weather_code || [])[i]);
        card.setAttribute('style', 'min-width:0;width:auto;background:rgba(255,255,255,0.06);border-radius:14px;padding:8px 6px;text-align:center;color:#e2e8f0;display:flex;flex-direction:column;gap:3px;border:1px solid rgba(255,255,255,0.08);overflow:hidden;');

        const dayEl = document.createElement('div');
        dayEl.className = 'fc-day';
        dayEl.textContent = dayName;
        dayEl.setAttribute('style', 'font-size:0.75rem;font-weight:800;color:#cbd5e1;letter-spacing:0.08em;text-transform:uppercase;');

        const dateEl = document.createElement('div');
        dateEl.className = 'fc-date';
        dateEl.textContent = monthName + ' ' + dayNum;
        dateEl.setAttribute('style', 'font-size:0.68rem;color:#94a3b8;');

        const tempsEl = document.createElement('div');
        tempsEl.className = 'fc-temps';
        tempsEl.textContent = maxT + '° / ' + minT + '°';
        tempsEl.setAttribute('style', 'font-size:0.9rem;font-weight:800;color:#f1f5f9;');

        const barWrap = document.createElement('div');
        barWrap.className = 'fc-bar';
        barWrap.setAttribute('style', 'display:flex;align-items:center;gap:8px;');
        const bar = document.createElement('div');
        bar.setAttribute('style', 'height:6px;border-radius:999px;background:linear-gradient(90deg, #22d3ee, #f59e0b);opacity:0.9;width:' + barWidth + '%;');
        barWrap.appendChild(bar);

        const condEl = document.createElement('div');
        condEl.className = 'fc-cond';
        condEl.textContent = condition;
        condEl.setAttribute('style', 'font-size:0.72rem;color:#cbd5e1;line-height:1.3;');

        const precipEl = document.createElement('div');
        precipEl.className = 'fc-precip';
        precipEl.textContent = precipText + ' mm';
        precipEl.setAttribute('style', 'font-size:0.68rem;color:#7dd3fc;');

        card.appendChild(dayEl);
        card.appendChild(dateEl);
        card.appendChild(tempsEl);
        card.appendChild(barWrap);
        card.appendChild(condEl);
        card.appendChild(precipEl);
        row.appendChild(card);
      }
    });
  }

  try {
    const started = loadWeather();
    if (started && typeof started.then === 'function') {
    } else {
    }
  } catch (e) {
  }

  function renderFeatured() {
    const container = document.getElementById('featured-events');
    if (!container) return;
    const now = new Date();
    now.setHours(0,0,0,0);
    // Only show upcoming events from events.json, not "TBD", "Spring", etc.
    const featured = EVENTS.filter(ev => {
      const d = new Date(ev.date + 'T12:00:00');
      return d >= now && ev.date && ev.date.match(/^\d{4}-\d{2}-\d{2}$/);
    }).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 6);

    if (!featured.length) {
      container.innerHTML = '<div class="muted" style="padding:14px;">No featured events coming up — check back soon!</div>';
      return;
    }

    container.innerHTML = featured.map(ev => `
      <a class="featured-card bubble" href="${ev.link || '#'}" target="_blank" rel="noopener" data-category="${ev.category}">
        <div class="row">
          <div class="badge-row">
            <span class="date-badge">${ev.date}</span>
            <span class="cat-badge">${ev.category}</span>
          </div>
        </div>
        <div class="title">${ev.title}</div>
        <div class="meta">${ev.time}</div>
        <button class="copy-btn" data-copy="${`${ev.title}\n${ev.time}`.replace(/"/g, '&quot;')}">Copy</button>
      </a>
    `).join('');
  }

  function renderFamilyEvents() {
    const schoolBox = document.getElementById('family-school-events');
    const churchBox = document.getElementById('family-church-events');
    const garageBox = document.getElementById('family-garage-events');

    // Family page: derive from EVENTS by category — no hardcoded entries.
    const schoolEvents  = EVENTS.filter(e => /school|first day|grad/i.test(e.title));
    const churchEvents  = EVENTS.filter(e => /church|ministry/i.test(e.title));
    const garageEvents  = EVENTS.filter(e => /garage|sale/i.test(e.title));

    const renderCard = (ev) => {
      const link = ev.link || '#';
      return `
      <a class="day-event" href="${link}" target="_blank" rel="noopener" data-category="${ev.category || 'family'}">
        <div class="title">${ev.title}</div>
        <div class="time">${ev.date} · ${ev.time}</div>
        <div class="export-row"><button class="export-btn" data-export="ics" data-title="${ev.title.replace(/"/g, '&quot;')}" data-time="${ev.time.replace(/"/g, '&quot;')}" data-date="${ev.date}">📅 Add to Calendar</button></div>
        <button class="copy-btn" data-copy="${`${ev.title}
${ev.date} · ${ev.time}`.replace(/"/g, '&quot;')}">Copy</button>
      </a>
    `;
    };

    if (schoolBox) schoolBox.innerHTML = schoolEvents.map(renderCard).join('');
    if (churchBox) churchBox.innerHTML = churchEvents.map(renderCard).join('');
    if (garageBox) garageBox.innerHTML = garageEvents.map(renderCard).join('');
  }
  document.addEventListener('click', (ev) => {
    const btn = ev.target.closest('[data-export="ics"]');
    if (!btn) return;
    ev.preventDefault();
    addToCalendar(btn.dataset.title || '', btn.dataset.time || '', btn.dataset.date || '');
  });

  // "Add all events for this day" — calendar grid cell and day header.
  document.addEventListener('click', (ev) => {
    const btn = ev.target.closest('[data-add-day]');
    if (!btn) return;
    ev.preventDefault();
    ev.stopPropagation();
    addDayToCalendar(btn.dataset.addDay);
  });

  document.addEventListener('click', (ev) => {
    const copyBtn = ev.target.closest('.copy-btn');
    if (!copyBtn) return;
    ev.preventDefault();
    const text = copyBtn.dataset.copy || '';
    if (!text) return;
    const fallback = () => {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy'); } catch (e) { /* ignore */ }
      document.body.removeChild(ta);
      const original = copyBtn.textContent;
      copyBtn.textContent = 'Copied';
      copyBtn.disabled = true;
      setTimeout(() => {
        copyBtn.textContent = original;
        copyBtn.disabled = false;
      }, 1200);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(text).then(() => {
        const original = copyBtn.textContent;
        copyBtn.textContent = 'Copied';
        copyBtn.disabled = true;
        setTimeout(() => {
          copyBtn.textContent = original;
          copyBtn.disabled = false;
        }, 1200);
      }).catch(fallback);
    } else {
      fallback();
    }
  });

  const eventForm = document.getElementById('event-form');
  if (eventForm) {
    eventForm.addEventListener('submit', (ev) => {
      ev.preventDefault();
      const title = document.getElementById('evt-title').value.trim();
      const date = document.getElementById('evt-date').value;
      const time = document.getElementById('evt-time').value.trim();
      const category = document.getElementById('evt-category').value;
      const link = document.getElementById('evt-link').value.trim();
      const desc = document.getElementById('evt-desc').value.trim();
      if (!title || !date) {
        alert('Please provide an event title and date.');
        return;
      }
      const subject = encodeURIComponent('Event Submission: ' + title);
      const body = encodeURIComponent(
        'Event Title: ' + title + '\\n' +
        'Date: ' + date + '\\n' +
        'Time: ' + (time || 'TBD') + '\\n' +
        'Category: ' + category + '\\n' +
        'Link: ' + (link || 'N/A') + '\\n' +
        'Description: ' + (desc || 'N/A') + '\\n\\nSubmitted from the Pembina Valley Events website.'
      );
      window.location.href = 'mailto:boomsecure@protonmail.com?subject=' + subject + '&body=' + body;
    });
  }