"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";

type CloseApproach = {
  id: string;
  name: string;
  date: string;
  distance_km: number;
  distance_ld: number;
  velocity_km_s: number | null;
};

type SolarEvent = {
  id: string;
  type: "flare" | "geomagnetic";
  date: string;
  title: string;
  severity: string;
};

type PeriodData = {
  start: string;
  end: string;
  summary: {
    close_approach_count: number;
    minimum_distance_km: number | null;
    minimum_distance_ld: number | null;
    flare_m_count: number;
    flare_x_count: number;
    geomagnetic_storm_count: number;
    level: number;
  };
  close_approaches: CloseApproach[];
  solar_events: SolarEvent[];
  incomplete: string[];
  cached: boolean;
};

type ApproachSort = "closest" | "furthest";

type EventListItem = {
  id: string;
  type: "asteroid" | SolarEvent["type"];
  date: string;
  title: string;
  value: string;
  detail?: string;
};

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

function formatDate(value: string) {
  const parsed = new Date(`${value}T00:00:00`);
  return Number.isNaN(parsed.getTime())
    ? value
    : new Intl.DateTimeFormat("ru-RU", {
        day: "numeric",
        month: "long",
        year: "numeric",
      }).format(parsed);
}

function isoDate(offsetDays = 0) {
  const date = new Date();
  date.setDate(date.getDate() + offsetDays);
  return date.toISOString().slice(0, 10);
}

function EventList({ items, emptyText }: { items: EventListItem[]; emptyText: string }) {
  return (
    <div className="event-list">
      {items.length ? items.map((item) => (
        <div className="event-row" key={`${item.id}-${item.date}`}>
          <span className={`dot ${item.type}`} />
          <div className="event-description">
            <strong>{item.title}</strong>
            <time>{formatDate(item.date)}</time>
          </div>
          <div className="event-value">
            <strong>{item.value}</strong>
            {item.detail && <small>{item.detail}</small>}
          </div>
        </div>
      )) : <div className="empty">{emptyText}</div>}
    </div>
  );
}

export default function Home() {
  const [start, setStart] = useState(() => isoDate(-30));
  const [end, setEnd] = useState(() => isoDate());
  const [data, setData] = useState<PeriodData | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [approachSort, setApproachSort] = useState<ApproachSort>("closest");

  async function load(nextStart = start, nextEnd = end) {
    setLoading(true);
    setError("");
    try {
      const response = await fetch(`${API_URL}/api/period?start=${nextStart}&end=${nextEnd}`);
      if (!response.ok) throw new Error((await response.json()).detail || "Ошибка загрузки");
      setData(await response.json());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ошибка загрузки");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function submit(event: FormEvent) {
    event.preventDefault();
    void load();
  }

  const approaches = useMemo(
    () =>
      [...(data?.close_approaches || [])].sort((a, b) =>
        approachSort === "closest" ? a.distance_km - b.distance_km : b.distance_km - a.distance_km
      ),
    [data, approachSort]
  );
  const flares = (data?.solar_events || []).filter((item) => item.type === "flare");
  const storms = (data?.solar_events || []).filter((item) => item.type === "geomagnetic");
  const approachItems: EventListItem[] = approaches.map((item) => ({
    id: item.id,
    type: "asteroid",
    date: item.date,
    title: item.name,
    value: `${item.distance_ld.toFixed(2)} LD`,
    detail: item.velocity_km_s ? `${item.velocity_km_s.toFixed(2)} км/с` : "—",
  }));
  const flareItems: EventListItem[] = flares.map((item) => ({
    id: item.id,
    type: item.type,
    date: item.date,
    title: item.title,
    value: item.severity,
  }));
  const stormItems: EventListItem[] = storms.map((item) => ({
    id: item.id,
    type: item.type,
    date: item.date,
    title: item.title,
    value: item.severity,
  }));

  const level = data?.summary.level ?? 0;
  const levelName = level < 3 ? "Спокойно" : level < 7 ? "Повышенная" : "Высокая";

  return (
    <main>
      <header className="topbar">
        <div className="brand">Космический монитор</div>
        <button className="refresh" onClick={() => load()} disabled={loading}>
          {loading ? "Обновление…" : "Обновить данные"}
        </button>
      </header>

      <section className="shell">
        <form className="filters" onSubmit={submit}>
          <label>Начало
            <input type="date" value={start} max={end} onChange={(event) => setStart(event.target.value)} />
          </label>
          <label>Конец
            <input type="date" value={end} min={start} onChange={(event) => setEnd(event.target.value)} />
          </label>
          <button type="submit" disabled={loading}>Показать</button>
        </form>

        {error && <div className="alert">Не удалось получить данные: {error}</div>}
        {data?.incomplete.length ? (
          <div className="alert warning">
            Часть источников недоступна: {data.incomplete.join(", ")}
          </div>
        ) : null}

        {data && (
          <>
            <section className="summary-grid">
              <article className="level-card">
                <div>
                  <p className="eyebrow">Уровень обстановки</p>
                  <div className="level-row"><strong>{level.toFixed(1)}</strong><span>/ 10</span></div>
                  <span className={`status level-${level >= 7 ? "high" : level >= 3 ? "medium" : "low"}`}>{levelName}</span>
                </div>
                <div className="orb"><span>{levelName[0]}</span></div>
              </article>
              <article className="metric-card">
                <p className="eyebrow">Сближения астероидов</p>
                <strong>{data.summary.close_approach_count}</strong>
                <span>за выбранный период</span>
              </article>
              <article className="metric-card">
                <p className="eyebrow">Минимальная дистанция</p>
                <strong>{data.summary.minimum_distance_ld?.toFixed(2) ?? "—"} LD</strong>
                <span>{data.summary.minimum_distance_km?.toLocaleString("ru-RU") ?? "—"} км</span>
              </article>
              <article className="metric-card">
                <p className="eyebrow">Солнечная активность</p>
                <strong>{data.summary.flare_m_count + data.summary.flare_x_count}</strong>
                <span>M: {data.summary.flare_m_count} · X: {data.summary.flare_x_count}</span>
              </article>
              <article className="metric-card">
                <p className="eyebrow">Геомагнитные бури</p>
                <strong>{data.summary.geomagnetic_storm_count}</strong>
                <span>Kp ≥ 5</span>
              </article>
            </section>

            <a className="export" href={`${API_URL}/api/export.csv?start=${start}&end=${end}`}>
              Скачать CSV
            </a>

            <div className="event-grid">
              <section className="panel">
                <div className="panel-head">
                  <h2>Сближения</h2>
                  <select
                    aria-label="Сортировка сближений"
                    value={approachSort}
                    onChange={(event) => setApproachSort(event.target.value as ApproachSort)}
                  >
                    <option value="closest">Ближе</option>
                    <option value="furthest">Дальше</option>
                  </select>
                </div>
                <EventList items={approachItems} emptyText="Сближений не найдено" />
              </section>

              <section className="panel">
                <div className="panel-head"><h2>Солнечные вспышки</h2></div>
                <EventList items={flareItems} emptyText="Вспышек не найдено" />
              </section>

              <section className="panel">
                <div className="panel-head"><h2>Геомагнитные бури</h2></div>
                <EventList items={stormItems} emptyText="Бурь не найдено" />
              </section>
            </div>
          </>
        )}
      </section>
    </main>
  );
}
