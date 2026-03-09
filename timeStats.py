import os
import requests
from datetime import datetime, timedelta
from dateutil import parser
from collections import defaultdict

API_BASE = "https://api.ticktick.com/open/v1"
TOKEN = os.environ.get("TICKTICK_TOKEN")
MAX_TASK_HOURS = 24
STEP_DAYS = 10


def get_headers():
    if not TOKEN:
        raise ValueError("Токен доступа не найден.")
    return {"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"}


def parse_date(date_str, end_of_day=False):
    dt = parser.parse(date_str)
    if end_of_day:
        dt = dt.replace(hour=23, minute=59, second=59, microsecond=0)
    else:
        dt = dt.replace(hour=0, minute=0, second=0, microsecond=0)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def get_projects():
    url = f"{API_BASE}/project"
    resp = requests.get(url, headers=get_headers())
    resp.raise_for_status()
    return resp.json()


def get_completed_tasks(project_ids, start_date, end_date):
    """
    Запрашивает выполненные задачи за один подынтервал.
    Возвращает список задач.
    """
    url = f"{API_BASE}/task/completed"
    payload = {"projectIds": project_ids, "startDate": start_date, "endDate": end_date}
    resp = requests.post(url, headers=get_headers(), json=payload)
    resp.raise_for_status()
    return resp.json()


def get_all_completed_tasks(project_ids, start_date, end_date, step_days=STEP_DAYS):
    """
    Разбивает большой интервал на подынтервалы и собирает все задачи.
    """
    all_tasks = []
    seen_ids = set()

    start_dt = parser.parse(start_date)
    end_dt = parser.parse(end_date)

    current_start = start_dt
    while current_start < end_dt:
        current_end = min(current_start + timedelta(days=step_days), end_dt)
        start_str = current_start.strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        end_str = current_end.strftime("%Y-%m-%dT%H:%M:%S.000+0000")

        try:
            tasks = get_completed_tasks(project_ids, start_str, end_str)
        except Exception as e:
            print(f"  Ошибка при запросе подынтервала: {e}")
            current_start = current_end
            continue

        if len(tasks) >= 200:
            print(
                f"  ВНИМАНИЕ: получено {len(tasks)} задач (возможно, достигнут лимит API). Уменьшите STEP_DAYS для большей точности."
            )

        new_count = 0
        for task in tasks:
            task_id = task.get("id")
            if task_id and task_id not in seen_ids:
                seen_ids.add(task_id)
                all_tasks.append(task)
                new_count += 1

        current_start = current_end

    return all_tasks


def calculate_duration(start_str, due_str, task_title=""):
    """
    Считает длительность как dueDate - startDate (в часах).
    Если какая-то дата отсутствует, возвращает 0.
    Если результат больше MAX_TASK_HOURS, обрезает и выводит предупреждение.
    """
    if not start_str or not due_str:
        return 0.0
    try:
        start = parser.parse(start_str)
        due = parser.parse(due_str)
        delta = due - start
        hours = delta.total_seconds() / 3600.0
        if hours <= 0:
            return 0.0
        if hours > MAX_TASK_HOURS:
            print(
                f"  Предупреждение: {task_title} длится {hours:.1f} ч (> {MAX_TASK_HOURS}), обрезано до {MAX_TASK_HOURS} ч"
            )
            return MAX_TASK_HOURS
        return hours
    except Exception as e:
        return 0.0


def process_tasks(tasks, project_name_map):
    totals = defaultdict(float)

    for task in tasks:
        if task.get("isAllDay", False):
            continue

        due = task.get("dueDate")
        dur = calculate_duration(
            task.get("startDate"),
            due,
            f"задача '{task.get('title', '')}'",
        )
        if dur > 0:
            totals[task["projectId"]] += dur
    return totals


def main():
    global TOKEN
    if not TOKEN:
        TOKEN = input("Введите ваш Access Token: ").strip()
    start_input = input("Введите начальную дату (например, 2026-03-01): ").strip()
    end_input = input("Введите конечную дату (например, 2026-03-05): ").strip()

    try:
        start_date = parse_date(start_input, end_of_day=False)
        end_date = parse_date(end_input, end_of_day=True)
        # print(f"Запрошенный диапазон (UTC): {start_date} - {end_date}")
    except Exception as e:
        print("Ошибка при разборе даты:", e)
        return

    try:
        projects = get_projects()
        project_ids = [p["id"] for p in projects]
        project_name_map = {p["id"]: p["name"] for p in projects}

        print("Собираю выполненные задачи за период...")
        all_tasks = get_all_completed_tasks(
            project_ids, start_date, end_date, step_days=STEP_DAYS
        )
        print(f"Всего получено уникальных задач: {len(all_tasks)}")

        totals = process_tasks(all_tasks, project_name_map)

        print(f"\nСуммарное время по категориям (в часах):")
        for pid, hours in totals.items():
            name = project_name_map.get(pid, "Неизвестная категория")
            print(f"  {name}: {hours:.2f} ч")

        if not totals:
            print("  Нет данных о затраченном времени.")

    except requests.exceptions.RequestException as e:
        print("Ошибка при обращении к API:", e)
        if e.response is not None:
            print("Ответ сервера:", e.response.text)
    except Exception as e:
        print("Произошла ошибка:", e)


if __name__ == "__main__":
    main()
