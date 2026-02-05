import asyncio
import aiosqlite
import logging
from datetime import datetime, timedelta
from typing import Optional
from aiogram import Bot, Dispatcher, Router, F
from aiogram.types import (
    Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton,
    ReplyKeyboardMarkup, KeyboardButton, FSInputFile
)
from aiogram.filters import Command, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from apscheduler.schedulers.asyncio import AsyncIOScheduler

# ==================== НАСТРОЙКИ ====================
BOT_TOKEN = "8526662767:AAE5WI1Tb_deG51qQAJgaWwWzVVseSSEvYk"
ADMIN_IDS = [8112974330]  # Замените на ваш Telegram ID
DB_PATH = "bot_database.db"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
router = Router()
dp.include_router(router)
scheduler = AsyncIOScheduler()

# ==================== FSM СОСТОЯНИЯ ====================
class UserStates(StatesGroup):
    waiting_screenshot = State()
    waiting_card_data = State()
    waiting_help_message = State()

class AdminStates(StatesGroup):
    waiting_broadcast_text = State()
    waiting_broadcast_photo = State()
    waiting_broadcast_buttons = State()
    waiting_broadcast_time = State()
    waiting_user_search = State()
    waiting_balance_change = State()
    waiting_edit_welcome = State()
    waiting_edit_category = State()
    waiting_edit_task_desc = State()
    waiting_edit_task_link = State()
    waiting_bonus_amount = State()
    waiting_min_withdraw = State()
    waiting_ref_percent = State()
    waiting_reject_reason = State()

# ==================== БАЗА ДАННЫХ ====================
async def init_db():
    async with aiosqlite.connect(DB_PATH) as db:
        await db.executescript('''
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER UNIQUE,
                username TEXT,
                full_name TEXT,
                balance REAL DEFAULT 0,
                hold_balance REAL DEFAULT 0,
                ref_balance REAL DEFAULT 0,
                ref_hold_balance REAL DEFAULT 0,
                referrer_id INTEGER,
                age_group TEXT,
                tasks_completed INTEGER DEFAULT 0,
                tasks_hold INTEGER DEFAULT 0,
                is_blocked INTEGER DEFAULT 0,
                bonus_received INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            
            CREATE TABLE IF NOT EXISTS tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT,
                subcategory TEXT,
                name TEXT,
                description TEXT,
                reward REAL,
                link TEXT,
                is_active INTEGER DEFAULT 1
            );
            
            CREATE TABLE IF NOT EXISTS user_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                task_id INTEGER,
                status TEXT DEFAULT 'pending',
                screenshot_file_id TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP
            );
            
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT
            );
            
            CREATE TABLE IF NOT EXISTS withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                amount REAL,
                card_data TEXT,
                status TEXT DEFAULT 'pending',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            
            CREATE TABLE IF NOT EXISTS broadcasts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT,
                photo_file_id TEXT,
                buttons TEXT,
                scheduled_time TIMESTAMP,
                is_sent INTEGER DEFAULT 0
            );
        ''')
        
        # Дефолтные настройки
        defaults = [
            ('welcome_text', '🎉 Добро пожаловать в бот для заработка!\n\nЗдесь вы можете заработать деньги, тестируя банковские продукты.\n\n💰 Оформляйте карты и счета - получайте вознаграждение!'),
            ('bonus_amount', '100'),
            ('min_withdraw', '500'),
            ('ref_percent', '10'),
            ('info_text', '📌 Информация о боте:\n\n🔹 Задания - выполняйте задания и зарабатывайте\n🔹 Профиль - ваша статистика и баланс\n🔹 Рефералы - приглашайте друзей и получайте % от их заработка\n🔹 Бонус - получите бонус при регистрации\n🔹 Вывод от 500₽')
        ]
        for key, value in defaults:
            await db.execute('INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)', (key, value))
        
        # Дефолтные задания
        tasks = [
            # Дебетовые карты
            ('cards', 'debit', 'Тинькофф Дебетовая', 'Оформите дебетовую карту Тинькофф и получите её', 500, 'https://tinkoff.ru'),
            ('cards', 'debit', 'Альфа Дебетовая', 'Оформите дебетовую карту Альфа-Банка', 400, 'https://alfabank.ru'),
            ('cards', 'debit', 'Сбер Дебетовая', 'Оформите дебетовую карту Сбербанка', 300, 'https://sber.ru'),
            # Кредитные карты
            ('cards', 'credit', 'Тинькофф Кредитная', 'Оформите кредитную карту Тинькофф', 1000, 'https://tinkoff.ru'),
            ('cards', 'credit', 'Альфа Кредитная', 'Оформите кредитную карту Альфа-Банка', 800, 'https://alfabank.ru'),
            # Бизнес карты основные
            ('business', 'main', 'Сбер Бизнес', 'Откройте счёт для бизнеса в Сбербанке', 3000, 'https://sber.ru'),
            ('business', 'main', 'Озон Бизнес', 'Откройте счёт Озон Банк для бизнеса', 1000, 'https://ozon.ru'),
            ('business', 'main', 'Альфа Бизнес', 'Откройте счёт Альфа-Банк для бизнеса', 1500, 'https://alfabank.ru'),
            ('business', 'main', 'Тбанк Бизнес', 'Откройте счёт Т-Банк для бизнеса', 1500, 'https://tbank.ru'),
            ('business', 'main', 'Фора Банк Бизнес', 'Откройте счёт Фора Банк для бизнеса', 1500, 'https://forabank.ru'),
            ('business', 'main', 'ПСБ Счёт', 'Откройте счёт в ПСБ для бизнеса', 1500, 'https://psbank.ru'),
            ('business', 'main', 'Банк СПб Счёт', 'Откройте счёт в Банке СПб', 1000, 'https://bspb.ru'),
            ('business', 'main', 'Левобережный Счёт', 'Откройте счёт в Левобережном банке', 1000, 'https://nskbl.ru'),
            ('business', 'main', 'Контурбанк Счёт', 'Откройте счёт в Контур банке', 1000, 'https://kontur.ru'),
            # Бизнес карты остальные
            ('business', 'other', 'АТБ Бизнес-карта', 'Откройте бизнес-карту АТБ', 1500, 'https://atb.su'),
            ('business', 'other', 'Газпром Бизнес-карта', 'Откройте бизнес-карту Газпромбанка', 2000, 'https://gazprombank.ru'),
            ('business', 'other', 'Уралсиб Бизнес-карта', 'Откройте бизнес-карту Уралсиб (ИП > 1 месяца)', 2000, 'https://uralsib.ru'),
            ('business', 'other', 'Точка Банк Бизнес-карта', 'Откройте бизнес-карту Точка', 2000, 'https://tochka.com'),
            ('business', 'other', 'ЛОКО-банк Бизнес-карта', 'Откройте бизнес-карту ЛОКО-банка', 1500, 'https://lockobank.ru'),
            ('business', 'other', 'ОТП-банк Бизнес-карта', 'Откройте бизнес-карту ОТП-банка', 1500, 'https://otpbank.ru'),
            ('business', 'other', 'Контур-банк Бизнес-карта', 'Откройте бизнес-карту Контур-банка', 1500, 'https://kontur.ru'),
            ('business', 'other', 'УБРИР Бизнес-карта', 'Откройте бизнес-карту УБРИР', 1500, 'https://ubrr.ru'),
        ]
        for task in tasks:
            await db.execute('''
                INSERT OR IGNORE INTO tasks (category, subcategory, name, description, reward, link)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', task)
        
        await db.commit()

async def get_setting(key: str) -> str:
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute('SELECT value FROM settings WHERE key = ?', (key,))
        row = await cursor.fetchone()
        return row[0] if row else ''

async def set_setting(key: str, value: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)', (key, value))
        await db.commit()

async def get_user(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
        return await cursor.fetchone()

async def create_user(user_id: int, username: str, full_name: str, referrer_id: int = None):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT OR IGNORE INTO users (user_id, username, full_name, referrer_id)
            VALUES (?, ?, ?, ?)
        ''', (user_id, username, full_name, referrer_id))
        await db.commit()

async def update_user(user_id: int, **kwargs):
    async with aiosqlite.connect(DB_PATH) as db:
        for key, value in kwargs.items():
            await db.execute(f'UPDATE users SET {key} = ? WHERE user_id = ?', (value, user_id))
        await db.commit()

async def get_all_users():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT * FROM users')
        return await cursor.fetchall()

async def get_referrals(user_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT * FROM users WHERE referrer_id = ?', (user_id,))
        return await cursor.fetchall()

async def get_tasks(category: str = None, subcategory: str = None):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if subcategory:
            cursor = await db.execute(
                'SELECT * FROM tasks WHERE category = ? AND subcategory = ? AND is_active = 1',
                (category, subcategory)
            )
        elif category:
            cursor = await db.execute(
                'SELECT * FROM tasks WHERE category = ? AND is_active = 1',
                (category,)
            )
        else:
            cursor = await db.execute('SELECT * FROM tasks WHERE is_active = 1')
        return await cursor.fetchall()

async def get_task(task_id: int):
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT * FROM tasks WHERE id = ?', (task_id,))
        return await cursor.fetchone()

async def create_user_task(user_id: int, task_id: int, screenshot_file_id: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT INTO user_tasks (user_id, task_id, screenshot_file_id, status)
            VALUES (?, ?, ?, 'pending')
        ''', (user_id, task_id, screenshot_file_id))
        await db.commit()

async def get_pending_tasks():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('''
            SELECT ut.*, t.name as task_name, t.category, t.reward, u.username, u.full_name
            FROM user_tasks ut
            JOIN tasks t ON ut.task_id = t.id
            JOIN users u ON ut.user_id = u.user_id
            WHERE ut.status = 'pending'
            ORDER BY ut.created_at
        ''')
        return await cursor.fetchall()

async def get_processing_tasks():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('''
            SELECT ut.*, t.name as task_name, t.category, t.reward, u.username, u.full_name
            FROM user_tasks ut
            JOIN tasks t ON ut.task_id = t.id
            JOIN users u ON ut.user_id = u.user_id
            WHERE ut.status = 'processing'
            ORDER BY ut.created_at
        ''')
        return await cursor.fetchall()

async def update_user_task(task_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            UPDATE user_tasks SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?
        ''', (status, task_id))
        await db.commit()

async def create_withdrawal(user_id: int, amount: float, card_data: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('''
            INSERT INTO withdrawals (user_id, amount, card_data) VALUES (?, ?, ?)
        ''', (user_id, amount, card_data))
        await db.commit()

async def get_pending_withdrawals():
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('''
            SELECT w.*, u.username, u.full_name, u.balance
            FROM withdrawals w
            JOIN users u ON w.user_id = u.user_id
            WHERE w.status = 'pending'
            ORDER BY w.created_at
        ''')
        return await cursor.fetchall()

async def update_withdrawal(withdrawal_id: int, status: str):
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute('UPDATE withdrawals SET status = ? WHERE id = ?', (status, withdrawal_id))
        await db.commit()

async def get_stats():
    async with aiosqlite.connect(DB_PATH) as db:
        cursor = await db.execute('SELECT COUNT(*) FROM users')
        total_users = (await cursor.fetchone())[0]
        
        cursor = await db.execute('SELECT COUNT(*) FROM users WHERE date(created_at) = date("now")')
        today_users = (await cursor.fetchone())[0]
        
        cursor = await db.execute('SELECT SUM(balance + hold_balance) FROM users')
        total_balance = (await cursor.fetchone())[0] or 0
        
        cursor = await db.execute('SELECT COUNT(*) FROM user_tasks WHERE status = "completed"')
        completed_tasks = (await cursor.fetchone())[0]
        
        cursor = await db.execute('SELECT COUNT(*) FROM user_tasks WHERE status = "pending"')
        pending_tasks = (await cursor.fetchone())[0]
        
        cursor = await db.execute('SELECT COUNT(*) FROM user_tasks WHERE status = "processing"')
        processing_tasks = (await cursor.fetchone())[0]
        
        return {
            'total_users': total_users,
            'today_users': today_users,
            'total_balance': total_balance,
            'completed_tasks': completed_tasks,
            'pending_tasks': pending_tasks,
            'processing_tasks': processing_tasks
        }

# ==================== КЛАВИАТУРЫ ====================
def main_menu_kb():
    return ReplyKeyboardMarkup(keyboard=[
        [KeyboardButton(text="📋 Задания"), KeyboardButton(text="👤 Профиль")],
        [KeyboardButton(text="ℹ️ Информация"), KeyboardButton(text="🆘 Помощь")],
        [KeyboardButton(text="👥 Рефералы"), KeyboardButton(text="🎁 Бонус")],
        [KeyboardButton(text="💸 Вывод")]
    ], resize_keyboard=True)

def admin_menu_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📨 Рассылка", callback_data="admin_broadcast")],
        [InlineKeyboardButton(text="📊 Статистика", callback_data="admin_stats")],
        [InlineKeyboardButton(text="🔍 Поиск пользователя", callback_data="admin_search")],
        [InlineKeyboardButton(text="✏️ Редактировать", callback_data="admin_edit")],
        [InlineKeyboardButton(text="📝 На проверке", callback_data="admin_pending")],
        [InlineKeyboardButton(text="⏳ В обработке", callback_data="admin_processing")],
        [InlineKeyboardButton(text="💰 Запросы на вывод", callback_data="admin_withdrawals")],
        [InlineKeyboardButton(text="⚙️ Настройки", callback_data="admin_settings")]
    ])

def age_selection_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="14+", callback_data="age_14")],
        [InlineKeyboardButton(text="18+", callback_data="age_18")]
    ])

def tasks_category_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Карты", callback_data="cat_cards")],
        [InlineKeyboardButton(text="🏢 До 23500₽ на бизнес картах", callback_data="cat_business")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_main")]
    ])

def cards_subcategory_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💳 Дебетовые карты", callback_data="subcat_debit")],
        [InlineKeyboardButton(text="💰 Кредитные карты", callback_data="subcat_credit")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_tasks")]
    ])

def business_subcategory_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏦 Сбер - 3000₽", callback_data="task_6")],
        [InlineKeyboardButton(text="🛒 Озон - 1000₽", callback_data="task_7")],
        [InlineKeyboardButton(text="🅰️ Альфа - 1500₽", callback_data="task_8")],
        [InlineKeyboardButton(text="🟡 Тбанк - 1500₽", callback_data="task_9")],
        [InlineKeyboardButton(text="🏛️ Фора Банк - 1500₽", callback_data="task_10")],
        [InlineKeyboardButton(text="💼 ПСБ Счёт - 1500₽", callback_data="task_11")],
        [InlineKeyboardButton(text="🏙️ Банк СПб - 1000₽", callback_data="task_12")],
        [InlineKeyboardButton(text="🌊 Левобережный - 1000₽", callback_data="task_13")],
        [InlineKeyboardButton(text="📊 Контурбанк - 1000₽", callback_data="task_14")],
        [InlineKeyboardButton(text="📦 Остальные счета (15000₽)", callback_data="subcat_other")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_tasks")]
    ])

def other_business_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="1️⃣ АТБ - 1500₽", callback_data="task_15")],
        [InlineKeyboardButton(text="2️⃣ Газпром - 2000₽", callback_data="task_16")],
        [InlineKeyboardButton(text="3️⃣ Уралсиб - 2000₽ (ИП > 1 мес)", callback_data="task_17")],
        [InlineKeyboardButton(text="4️⃣ Точка Банк - 2000₽", callback_data="task_18")],
        [InlineKeyboardButton(text="5️⃣ ЛОКО-банк - 1500₽", callback_data="task_19")],
        [InlineKeyboardButton(text="6️⃣ ОТП-банк - 1500₽", callback_data="task_20")],
        [InlineKeyboardButton(text="7️⃣ Контур-банк - 1500₽", callback_data="task_21")],
        [InlineKeyboardButton(text="8️⃣ УБРИР - 1500₽", callback_data="task_22")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="cat_business")]
    ])

def back_to_tasks_kb():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 Назад", callback_data="back_tasks")]
    ])

# ==================== ОБРАБОТЧИКИ ====================
@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    user_id = message.from_user.id
    username = message.from_user.username or ""
    full_name = message.from_user.full_name or ""
    
    # Проверка реферала
    referrer_id = None
    args = message.text.split()
    if len(args) > 1:
        try:
            referrer_id = int(args[1])
            if referrer_id == user_id:
                referrer_id = None
        except:
            pass
    
    user = await get_user(user_id)
    
    if not user:
        await create_user(user_id, username, full_name, referrer_id)
        welcome_text = await get_setting('welcome_text')
        await message.answer(
            f"{welcome_text}\n\n❓ Укажите вашу возрастную категорию:",
            reply_markup=age_selection_kb()
        )
    else:
        if user['is_blocked']:
            await message.answer("❌ Вы заблокированы в боте.")
            return
        await message.answer("👋 С возвращением!", reply_markup=main_menu_kb())

@router.callback_query(F.data.startswith("age_"))
async def process_age(callback: CallbackQuery):
    age_group = callback.data.split("_")[1]
    await update_user(callback.from_user.id, age_group=f"{age_group}+")
    await callback.message.edit_text(f"✅ Возраст сохранён: {age_group}+")
    await callback.message.answer("🎉 Добро пожаловать! Используйте меню ниже:", reply_markup=main_menu_kb())

@router.message(F.text == "📋 Задания")
async def show_tasks(message: Message):
    await message.answer(
        "📋 Выберите категорию заданий:",
        reply_markup=tasks_category_kb()
    )

@router.callback_query(F.data == "back_tasks")
async def back_to_tasks(callback: CallbackQuery):
    await callback.message.edit_text(
        "📋 Выберите категорию заданий:",
        reply_markup=tasks_category_kb()
    )

@router.callback_query(F.data == "back_main")
async def back_to_main(callback: CallbackQuery):
    await callback.message.delete()
    await callback.message.answer("🏠 Главное меню:", reply_markup=main_menu_kb())

@router.callback_query(F.data == "cat_cards")
async def show_cards_category(callback: CallbackQuery):
    await callback.message.edit_text(
        "💳 Выберите тип карты:",
        reply_markup=cards_subcategory_kb()
    )

@router.callback_query(F.data == "cat_business")
async def show_business_category(callback: CallbackQuery):
    await callback.message.edit_text(
        "🏢 Бизнес карты и счета (до 23500₽):\n\nВыберите банк:",
        reply_markup=business_subcategory_kb()
    )

@router.callback_query(F.data == "subcat_other")
async def show_other_business(callback: CallbackQuery):
    await callback.message.edit_text(
        "📦 Остальные счета (до 15000₽):\n\n⚠️ Для Уралсиб ИП должно быть больше месяца!",
        reply_markup=other_business_kb()
    )

@router.callback_query(F.data == "subcat_debit")
async def show_debit_tasks(callback: CallbackQuery):
    tasks = await get_tasks('cards', 'debit')
    if not tasks:
        await callback.answer("Нет доступных заданий", show_alert=True)
        return
    
    keyboard = []
    for task in tasks:
        keyboard.append([InlineKeyboardButton(
            text=f"{task['name']} - {int(task['reward'])}₽",
            callback_data=f"task_{task['id']}"
        )])
    keyboard.append([InlineKeyboardButton(text="🔙 Назад", callback_data="cat_cards")])
    
    await callback.message.edit_text(
        "💳 Дебетовые карты:\n\nВыберите задание:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
    )

@router.callback_query(F.data == "subcat_credit")
async def show_credit_tasks(callback: CallbackQuery):
    tasks = await get_tasks('cards', 'credit')
    if not tasks:
        await callback.answer("Нет доступных заданий", show_alert=True)
        return
    
    keyboard = []
    for task in tasks:
        keyboard.append([InlineKeyboardButton(
            text=f"{task['name']} - {int(task['reward'])}₽",
            callback_data=f"task_{task['id']}"
        )])
    keyboard.append([InlineKeyboardButton(text="🔙 Назад", callback_data="cat_cards")])
    
    await callback.message.edit_text(
        "💰 Кредитные карты:\n\nВыберите задание:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=keyboard)
    )

@router.callback_query(F.data.startswith("task_"))
async def show_task(callback: CallbackQuery, state: FSMContext):
    task_id = int(callback.data.split("_")[1])
    task = await get_task(task_id)
    
    if not task:
        await callback.answer("Задание не найдено", show_alert=True)
        return
    
    text = f"""📋 <b>{task['name']}</b>

💰 Вознаграждение: <b>{int(task['reward'])}₽</b>

📝 Описание:
{task['description']}

🔗 Ссылка: {task['link']}

📸 Отправьте скриншот подтверждения выполнения задания:"""
    
    await state.update_data(current_task_id=task_id)
    await state.set_state(UserStates.waiting_screenshot)
    
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔗 Перейти", url=task['link'])],
        [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_task")]
    ])
    
    await callback.message.edit_text(text, reply_markup=keyboard, parse_mode="HTML")

@router.callback_query(F.data == "cancel_task")
async def cancel_task(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "📋 Выберите категорию заданий:",
        reply_markup=tasks_category_kb()
    )

@router.message(UserStates.waiting_screenshot, F.photo)
async def receive_screenshot(message: Message, state: FSMContext):
    data = await state.get_data()
    task_id = data.get('current_task_id')
    
    if not task_id:
        await state.clear()
        await message.answer("❌ Ошибка. Попробуйте снова.", reply_markup=main_menu_kb())
        return
    
    screenshot_file_id = message.photo[-1].file_id
    await create_user_task(message.from_user.id, task_id, screenshot_file_id)
    
    task = await get_task(task_id)
    await message.answer(
        f"✅ Скриншот отправлен на проверку!\n\n"
        f"📋 Задание: {task['name']}\n"
        f"💰 Вознаграждение: {int(task['reward'])}₽\n\n"
        f"⏳ Ожидайте проверки администратором.",
        reply_markup=main_menu_kb()
    )
    
    # Уведомление админам
    user = await get_user(message.from_user.id)
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_photo(
                admin_id,
                screenshot_file_id,
                caption=f"📝 Новое задание на проверке!\n\n"
                        f"👤 Пользователь: {user['full_name']} (@{user['username']})\n"
                        f"🆔 ID: {message.from_user.id}\n"
                        f"📋 Задание: {task['name']}\n"
                        f"💰 Сумма: {int(task['reward'])}₽"
            )
        except:
            pass
    
    await state.clear()

@router.message(UserStates.waiting_screenshot)
async def wrong_screenshot(message: Message):
    await message.answer("❌ Пожалуйста, отправьте фото (скриншот)!")

@router.message(F.text == "👤 Профиль")
async def show_profile(message: Message):
    user = await get_user(message.from_user.id)
    if not user:
        await message.answer("❌ Профиль не найден. Нажмите /start")
        return
    
    referrals = await get_referrals(message.from_user.id)
    
    text = f"""👤 <b>Ваш профиль</b>

🆔 ID: <code>{user['user_id']}</code>
👤 Имя: {user['full_name']}
🎂 Возраст: {user['age_group'] or 'Не указан'}

💰 <b>Баланс:</b>
├ Доступно: <b>{user['balance']:.2f}₽</b>
├ В холде: <b>{user['hold_balance']:.2f}₽</b>
└ Всего: <b>{(user['balance'] + user['hold_balance']):.2f}₽</b>

👥 <b>Рефералы:</b>
├ Количество: <b>{len(referrals)}</b>
├ Заработано: <b>{user['ref_balance']:.2f}₽</b>
└ В холде: <b>{user['ref_hold_balance']:.2f}₽</b>

📋 <b>Задания:</b>
├ Выполнено: <b>{user['tasks_completed']}</b>
└ В холде: <b>{user['tasks_hold']}</b>

📅 Регистрация: {user['created_at']}"""
    
    await message.answer(text, parse_mode="HTML")

@router.message(F.text == "ℹ️ Информация")
async def show_info(message: Message):
    info_text = await get_setting('info_text')
    await message.answer(info_text)

@router.message(F.text == "🆘 Помощь")
async def show_help(message: Message, state: FSMContext):
    await state.set_state(UserStates.waiting_help_message)
    await message.answer(
        "💬 Напишите ваш вопрос или проблему, и мы ответим вам в ближайшее время:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_help")]
        ])
    )

@router.callback_query(F.data == "cancel_help")
async def cancel_help(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("✅ Отменено")
    await callback.message.answer("🏠 Главное меню:", reply_markup=main_menu_kb())

@router.message(UserStates.waiting_help_message)
async def receive_help_message(message: Message, state: FSMContext):
    user = await get_user(message.from_user.id)
    
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"🆘 <b>Запрос помощи</b>\n\n"
                f"👤 От: {user['full_name']} (@{user['username']})\n"
                f"🆔 ID: {message.from_user.id}\n\n"
                f"💬 Сообщение:\n{message.text}",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                    [InlineKeyboardButton(text="💬 Ответить", url=f"tg://user?id={message.from_user.id}")]
                ])
            )
        except:
            pass
    
    await message.answer("✅ Ваше сообщение отправлено! Ожидайте ответа.", reply_markup=main_menu_kb())
    await state.clear()

@router.message(F.text == "👥 Рефералы")
async def show_referrals(message: Message):
    user = await get_user(message.from_user.id)
    referrals = await get_referrals(message.from_user.id)
    ref_percent = await get_setting('ref_percent')
    
    ref_link = f"https://t.me/{(await bot.get_me()).username}?start={message.from_user.id}"
    
    text = f"""👥 <b>Реферальная система</b>

🔗 Ваша реферальная ссылка:
<code>{ref_link}</code>

📊 <b>Статистика:</b>
├ Рефералов: <b>{len(referrals)}</b>
├ Заработано: <b>{user['ref_balance']:.2f}₽</b>
├ В холде: <b>{user['ref_hold_balance']:.2f}₽</b>
└ Процент: <b>{ref_percent}%</b>

💡 Приглашайте друзей и получайте {ref_percent}% от их заработка!"""
    
    await message.answer(text, parse_mode="HTML")

@router.message(F.text == "🎁 Бонус")
async def show_bonus(message: Message):
    user = await get_user(message.from_user.id)
    bonus_amount = float(await get_setting('bonus_amount'))
    
    if user['bonus_received']:
        await message.answer("❌ Вы уже получили бонус!")
        return
    
    await update_user(message.from_user.id, 
                      balance=user['balance'] + bonus_amount,
                      bonus_received=1)
    
    await message.answer(f"🎉 Поздравляем! Вы получили бонус <b>{bonus_amount}₽</b>!", parse_mode="HTML")

@router.message(F.text == "💸 Вывод")
async def show_withdraw(message: Message, state: FSMContext):
    user = await get_user(message.from_user.id)
    min_withdraw = float(await get_setting('min_withdraw'))
    
    if user['balance'] < min_withdraw:
        await message.answer(
            f"❌ Минимальная сумма для вывода: {min_withdraw}₽\n"
            f"💰 Ваш баланс: {user['balance']:.2f}₽"
        )
        return
    
    await state.set_state(UserStates.waiting_card_data)
    await state.update_data(withdraw_amount=user['balance'])
    
    await message.answer(
        f"💸 <b>Вывод средств</b>\n\n"
        f"💰 Доступно: <b>{user['balance']:.2f}₽</b>\n\n"
        f"📝 Введите номер карты и название банка:\n"
        f"Пример: 2200 0000 0000 0000 Сбербанк",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_withdraw")]
        ])
    )

@router.callback_query(F.data == "cancel_withdraw")
async def cancel_withdraw(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("✅ Вывод отменён")

@router.message(UserStates.waiting_card_data)
async def process_card_data(message: Message, state: FSMContext):
    data = await state.get_data()
    amount = data.get('withdraw_amount', 0)
    
    user = await get_user(message.from_user.id)
    
    await create_withdrawal(message.from_user.id, amount, message.text)
    await update_user(message.from_user.id, balance=0)
    
    await message.answer(
        f"✅ Заявка на вывод создана!\n\n"
        f"💰 Сумма: {amount:.2f}₽\n"
        f"💳 Данные: {message.text}\n\n"
        f"⏳ Ожидайте обработки.",
        reply_markup=main_menu_kb()
    )
    
    # Уведомление админам
    for admin_id in ADMIN_IDS:
        try:
            await bot.send_message(
                admin_id,
                f"💸 <b>Новый запрос на вывод!</b>\n\n"
                f"👤 {user['full_name']} (@{user['username']})\n"
                f"🆔 ID: {user['user_id']}\n"
                f"💰 Сумма: {amount:.2f}₽\n"
                f"💳 Данные: {message.text}",
                parse_mode="HTML"
            )
        except:
            pass
    
    await state.clear()

# ==================== АДМИН ПАНЕЛЬ ====================
@router.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return
    
    await message.answer("🔐 <b>Админ-панель</b>", reply_markup=admin_menu_kb(), parse_mode="HTML")

@router.callback_query(F.data == "admin_stats")
async def admin_stats(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    stats = await get_stats()
    
    text = f"""📊 <b>Статистика бота</b>

👥 Всего пользователей: <b>{stats['total_users']}</b>
📅 Новых сегодня: <b>{stats['today_users']}</b>

💰 Общий баланс: <b>{stats['total_balance']:.2f}₽</b>

📋 <b>Задания:</b>
├ Выполнено: <b>{stats['completed_tasks']}</b>
├ На проверке: <b>{stats['pending_tasks']}</b>
└ В обработке: <b>{stats['processing_tasks']}</b>"""
    
    await callback.message.edit_text(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "admin_back")
async def admin_back(callback: CallbackQuery):
    await callback.message.edit_text("🔐 <b>Админ-панель</b>", reply_markup=admin_menu_kb(), parse_mode="HTML")

@router.callback_query(F.data == "admin_pending")
async def admin_pending(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    tasks = await get_pending_tasks()
    
    if not tasks:
        await callback.answer("Нет заданий на проверке", show_alert=True)
        return
    
    task = tasks[0]
    
    await bot.send_photo(
        callback.from_user.id,
        task['screenshot_file_id'],
        caption=f"📝 <b>Задание на проверке</b>\n\n"
                f"👤 {task['full_name']} (@{task['username']})\n"
                f"🆔 ID: {task['user_id']}\n"
                f"📋 Задание: {task['task_name']}\n"
                f"📂 Категория: {task['category']}\n"
                f"💰 Сумма: {int(task['reward'])}₽\n\n"
                f"📊 Всего на проверке: {len(tasks)}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"approve_{task['id']}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"reject_{task['id']}")
            ],
            [InlineKeyboardButton(text="➡️ Следующее", callback_data="admin_pending")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )
    await callback.message.delete()

@router.callback_query(F.data.startswith("approve_"))
async def approve_task(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    task_id = int(callback.data.split("_")[1])
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('''
            SELECT ut.*, t.reward, u.hold_balance, u.tasks_hold, u.referrer_id
            FROM user_tasks ut
            JOIN tasks t ON ut.task_id = t.id
            JOIN users u ON ut.user_id = u.user_id
            WHERE ut.id = ?
        ''', (task_id,))
        task = await cursor.fetchone()
    
    if not task:
        await callback.answer("Задание не найдено", show_alert=True)
        return
    
    await update_user_task(task_id, 'processing')
    await update_user(
        task['user_id'],
        hold_balance=task['hold_balance'] + task['reward'],
        tasks_hold=task['tasks_hold'] + 1
    )
    
    # Уведомление пользователю
    try:
        await bot.send_message(
            task['user_id'],
            f"⏳ Ваше задание принято в обработку!\n\n"
            f"💰 Сумма {int(task['reward'])}₽ добавлена в холд."
        )
    except:
        pass
    
    await callback.message.edit_caption(
        caption=callback.message.caption + "\n\n✅ <b>Отправлено в обработку</b>",
        parse_mode="HTML"
    )
    await callback.answer("✅ Задание отправлено в обработку")

@router.callback_query(F.data.startswith("reject_"))
async def reject_task(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    task_id = int(callback.data.split("_")[1])
    await state.update_data(reject_task_id=task_id)
    await state.set_state(AdminStates.waiting_reject_reason)
    
    await callback.message.edit_caption(
        caption=callback.message.caption + "\n\n📝 Введите причину отклонения:",
        parse_mode="HTML"
    )

@router.message(AdminStates.waiting_reject_reason)
async def process_reject_reason(message: Message, state: FSMContext):
    data = await state.get_data()
    task_id = data.get('reject_task_id')
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT user_id FROM user_tasks WHERE id = ?', (task_id,))
        task = await cursor.fetchone()
    
    if task:
        await update_user_task(task_id, 'rejected')
        try:
            await bot.send_message(
                task['user_id'],
                f"❌ Ваше задание отклонено.\n\n"
                f"📝 Причина: {message.text}"
            )
        except:
            pass
    
    await message.answer("✅ Задание отклонено", reply_markup=admin_menu_kb())
    await state.clear()

@router.callback_query(F.data == "admin_processing")
async def admin_processing(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    tasks = await get_processing_tasks()
    
    if not tasks:
        await callback.answer("Нет заданий в обработке", show_alert=True)
        return
    
    task = tasks[0]
    
    await bot.send_photo(
        callback.from_user.id,
        task['screenshot_file_id'],
        caption=f"⏳ <b>Задание в обработке</b>\n\n"
                f"👤 {task['full_name']} (@{task['username']})\n"
                f"🆔 ID: {task['user_id']}\n"
                f"📋 Задание: {task['task_name']}\n"
                f"💰 Сумма: {int(task['reward'])}₽\n\n"
                f"📊 Всего в обработке: {len(tasks)}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✅ Завершить", callback_data=f"complete_{task['id']}")],
            [InlineKeyboardButton(text="➡️ Следующее", callback_data="admin_processing")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )
    await callback.message.delete()

@router.callback_query(F.data.startswith("complete_"))
async def complete_task(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    task_id = int(callback.data.split("_")[1])
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('''
            SELECT ut.*, t.reward, u.balance, u.hold_balance, u.tasks_completed, u.tasks_hold, u.referrer_id
            FROM user_tasks ut
            JOIN tasks t ON ut.task_id = t.id
            JOIN users u ON ut.user_id = u.user_id
            WHERE ut.id = ?
        ''', (task_id,))
        task = await cursor.fetchone()
    
    if not task:
        await callback.answer("Задание не найдено", show_alert=True)
        return
    
    reward = task['reward']
    
    await update_user_task(task_id, 'completed')
    await update_user(
        task['user_id'],
        balance=task['balance'] + reward,
        hold_balance=task['hold_balance'] - reward,
        tasks_completed=task['tasks_completed'] + 1,
        tasks_hold=task['tasks_hold'] - 1
    )
    
    # Реферальные начисления
    if task['referrer_id']:
        ref_percent = float(await get_setting('ref_percent'))
        ref_reward = reward * ref_percent / 100
        referrer = await get_user(task['referrer_id'])
        if referrer:
            await update_user(
                task['referrer_id'],
                ref_balance=referrer['ref_balance'] + ref_reward
            )
            try:
                await bot.send_message(
                    task['referrer_id'],
                    f"💰 Вам начислено {ref_reward:.2f}₽ от заработка реферала!"
                )
            except:
                pass
    
    # Уведомление пользователю
    try:
        await bot.send_message(
            task['user_id'],
            f"✅ Задание выполнено!\n\n"
            f"💰 {int(reward)}₽ переведено на баланс."
        )
    except:
        pass
    
    await callback.message.edit_caption(
        caption=callback.message.caption + "\n\n✅ <b>Задание завершено</b>",
        parse_mode="HTML"
    )
    await callback.answer("✅ Задание завершено")

@router.callback_query(F.data == "admin_withdrawals")
async def admin_withdrawals(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    withdrawals = await get_pending_withdrawals()
    
    if not withdrawals:
        await callback.answer("Нет запросов на вывод", show_alert=True)
        return
    
    w = withdrawals[0]
    
    await callback.message.edit_text(
        f"💸 <b>Запрос на вывод</b>\n\n"
        f"👤 {w['full_name']} (@{w['username']})\n"
        f"🆔 ID: {w['user_id']}\n"
        f"💰 Сумма: {w['amount']:.2f}₽\n"
        f"💳 Данные: {w['card_data']}\n\n"
        f"📊 Всего запросов: {len(withdrawals)}",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Выполнено", callback_data=f"withdraw_done_{w['id']}"),
                InlineKeyboardButton(text="❌ Отклонить", callback_data=f"withdraw_reject_{w['id']}")
            ],
            [InlineKeyboardButton(text="➡️ Следующий", callback_data="admin_withdrawals")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data.startswith("withdraw_done_"))
async def withdraw_done(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    withdrawal_id = int(callback.data.split("_")[2])
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT user_id, amount FROM withdrawals WHERE id = ?', (withdrawal_id,))
        w = await cursor.fetchone()
    
    if w:
        await update_withdrawal(withdrawal_id, 'completed')
        try:
            await bot.send_message(w['user_id'], f"✅ Вывод {w['amount']:.2f}₽ выполнен!")
        except:
            pass
    
    await callback.message.edit_text(
        callback.message.text + "\n\n✅ <b>Выполнено</b>",
        parse_mode="HTML"
    )
    await callback.answer("✅ Вывод выполнен")

@router.callback_query(F.data.startswith("withdraw_reject_"))
async def withdraw_reject(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    withdrawal_id = int(callback.data.split("_")[2])
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cursor = await db.execute('SELECT user_id, amount FROM withdrawals WHERE id = ?', (withdrawal_id,))
        w = await cursor.fetchone()
    
    if w:
        await update_withdrawal(withdrawal_id, 'rejected')
        # Возврат денег
        user = await get_user(w['user_id'])
        await update_user(w['user_id'], balance=user['balance'] + w['amount'])
        try:
            await bot.send_message(w['user_id'], f"❌ Вывод {w['amount']:.2f}₽ отклонён. Деньги возвращены на баланс.")
        except:
            pass
    
    await callback.message.edit_text(
        callback.message.text + "\n\n❌ <b>Отклонено</b>",
        parse_mode="HTML"
    )
    await callback.answer("❌ Вывод отклонён")

@router.callback_query(F.data == "admin_search")
async def admin_search(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    await state.set_state(AdminStates.waiting_user_search)
    await callback.message.edit_text(
        "🔍 Введите ID или @username пользователя:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.message(AdminStates.waiting_user_search)
async def process_user_search(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    
    search = message.text.replace("@", "")
    
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        if search.isdigit():
            cursor = await db.execute('SELECT * FROM users WHERE user_id = ?', (int(search),))
        else:
            cursor = await db.execute('SELECT * FROM users WHERE username = ?', (search,))
        user = await cursor.fetchone()
    
    if not user:
        await message.answer("❌ Пользователь не найден", reply_markup=admin_menu_kb())
        await state.clear()
        return
    
    referrals = await get_referrals(user['user_id'])
    
    text = f"""👤 <b>Информация о пользователе</b>

🆔 ID: <code>{user['user_id']}</code>
👤 Имя: {user['full_name']}
📧 Username: @{user['username']}
🎂 Возраст: {user['age_group'] or 'Не указан'}
🚫 Заблокирован: {'Да' if user['is_blocked'] else 'Нет'}

💰 Баланс: {user['balance']:.2f}₽
⏳ В холде: {user['hold_balance']:.2f}₽
💎 Реф. баланс: {user['ref_balance']:.2f}₽
👥 Рефералов: {len(referrals)}
🎁 Бонус получен: {'Да' if user['bonus_received'] else 'Нет'}

📋 Выполнено: {user['tasks_completed']}
⏳ В холде: {user['tasks_hold']}

📅 Регистрация: {user['created_at']}"""
    
    await state.update_data(edit_user_id=user['user_id'])
    
    await message.answer(
        text,
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="💰 Изменить баланс", callback_data="user_edit_balance")],
            [InlineKeyboardButton(text="🚫 Заблокировать" if not user['is_blocked'] else "✅ Разблокировать", 
                                  callback_data="user_toggle_block")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )
    await state.clear()
    await state.update_data(edit_user_id=user['user_id'])

@router.callback_query(F.data == "user_edit_balance")
async def user_edit_balance(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    await state.set_state(AdminStates.waiting_balance_change)
    await callback.message.edit_text(
        "💰 Введите новый баланс (число):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.message(AdminStates.waiting_balance_change)
async def process_balance_change(message: Message, state: FSMContext):
    if message.from_user.id not in ADMIN_IDS:
        return
    
    try:
        new_balance = float(message.text)
    except:
        await message.answer("❌ Введите число!")
        return
    
    data = await state.get_data()
    user_id = data.get('edit_user_id')
    
    if user_id:
        await update_user(user_id, balance=new_balance)
        await message.answer(f"✅ Баланс изменён на {new_balance}₽", reply_markup=admin_menu_kb())
    
    await state.clear()

@router.callback_query(F.data == "user_toggle_block")
async def user_toggle_block(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    data = await state.get_data()
    user_id = data.get('edit_user_id')
    
    if user_id:
        user = await get_user(user_id)
        new_status = 0 if user['is_blocked'] else 1
        await update_user(user_id, is_blocked=new_status)
        
        status_text = "заблокирован" if new_status else "разблокирован"
        await callback.answer(f"✅ Пользователь {status_text}")
        await callback.message.edit_text(f"✅ Пользователь {status_text}", reply_markup=admin_menu_kb())

@router.callback_query(F.data == "admin_settings")
async def admin_settings(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    bonus = await get_setting('bonus_amount')
    min_withdraw = await get_setting('min_withdraw')
    ref_percent = await get_setting('ref_percent')
    
    await callback.message.edit_text(
        f"⚙️ <b>Настройки</b>\n\n"
        f"🎁 Бонус: {bonus}₽\n"
        f"💸 Мин. вывод: {min_withdraw}₽\n"
        f"👥 Реф. процент: {ref_percent}%",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🎁 Изменить бонус", callback_data="set_bonus")],
            [InlineKeyboardButton(text="💸 Изменить мин. вывод", callback_data="set_min_withdraw")],
            [InlineKeyboardButton(text="👥 Изменить реф. %", callback_data="set_ref_percent")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "set_bonus")
async def set_bonus(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_bonus_amount)
    await callback.message.edit_text("🎁 Введите новую сумму бонуса:")

@router.message(AdminStates.waiting_bonus_amount)
async def process_bonus_amount(message: Message, state: FSMContext):
    try:
        amount = float(message.text)
        await set_setting('bonus_amount', str(amount))
        await message.answer(f"✅ Бонус изменён на {amount}₽", reply_markup=admin_menu_kb())
    except:
        await message.answer("❌ Введите число!")
    await state.clear()

@router.callback_query(F.data == "set_min_withdraw")
async def set_min_withdraw_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_min_withdraw)
    await callback.message.edit_text("💸 Введите минимальную сумму вывода:")

@router.message(AdminStates.waiting_min_withdraw)
async def process_min_withdraw(message: Message, state: FSMContext):
    try:
        amount = float(message.text)
        await set_setting('min_withdraw', str(amount))
        await message.answer(f"✅ Мин. вывод изменён на {amount}₽", reply_markup=admin_menu_kb())
    except:
        await message.answer("❌ Введите число!")
    await state.clear()

@router.callback_query(F.data == "set_ref_percent")
async def set_ref_percent_handler(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_ref_percent)
    await callback.message.edit_text("👥 Введите реферальный процент:")

@router.message(AdminStates.waiting_ref_percent)
async def process_ref_percent(message: Message, state: FSMContext):
    try:
        percent = float(message.text)
        await set_setting('ref_percent', str(percent))
        await message.answer(f"✅ Реф. процент изменён на {percent}%", reply_markup=admin_menu_kb())
    except:
        await message.answer("❌ Введите число!")
    await state.clear()

@router.callback_query(F.data == "admin_edit")
async def admin_edit(callback: CallbackQuery):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    await callback.message.edit_text(
        "✏️ <b>Редактирование</b>\n\nВыберите что редактировать:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="👋 Приветствие", callback_data="edit_welcome")],
            [InlineKeyboardButton(text="ℹ️ Информация", callback_data="edit_info")],
            [InlineKeyboardButton(text="🔙 Назад", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "edit_welcome")
async def edit_welcome(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_edit_welcome)
    current = await get_setting('welcome_text')
    await callback.message.edit_text(
        f"👋 Текущее приветствие:\n\n{current}\n\n📝 Введите новое приветствие:"
    )

@router.message(AdminStates.waiting_edit_welcome)
async def process_edit_welcome(message: Message, state: FSMContext):
    await set_setting('welcome_text', message.text)
    await message.answer("✅ Приветствие обновлено!", reply_markup=admin_menu_kb())
    await state.clear()

@router.callback_query(F.data == "edit_info")
async def edit_info(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_edit_category)
    current = await get_setting('info_text')
    await callback.message.edit_text(
        f"ℹ️ Текущая информация:\n\n{current}\n\n📝 Введите новый текст:"
    )

@router.message(AdminStates.waiting_edit_category)
async def process_edit_info(message: Message, state: FSMContext):
    await set_setting('info_text', message.text)
    await message.answer("✅ Информация обновлена!", reply_markup=admin_menu_kb())
    await state.clear()

# ==================== РАССЫЛКА ====================
@router.callback_query(F.data == "admin_broadcast")
async def admin_broadcast(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id not in ADMIN_IDS:
        return
    
    await state.set_state(AdminStates.waiting_broadcast_text)
    await state.update_data(broadcast_photo=None, broadcast_buttons=None, broadcast_time=None)
    
    await callback.message.edit_text(
        "📨 <b>Рассылка</b>\n\n📝 Введите текст рассылки:",
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.message(AdminStates.waiting_broadcast_text)
async def process_broadcast_text(message: Message, state: FSMContext):
    await state.update_data(broadcast_text=message.text)
    await state.set_state(AdminStates.waiting_broadcast_photo)
    
    await message.answer(
        "📸 Отправьте фото для рассылки или нажмите 'Пропустить':",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="skip_photo")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "skip_photo", AdminStates.waiting_broadcast_photo)
async def skip_photo(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_broadcast_buttons)
    await callback.message.edit_text(
        "🔘 Добавить кнопки? Формат:\nТекст1 - ссылка1\nТекст2 - ссылка2\n\nИли нажмите 'Пропустить':",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="skip_buttons")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.message(AdminStates.waiting_broadcast_photo, F.photo)
async def process_broadcast_photo(message: Message, state: FSMContext):
    await state.update_data(broadcast_photo=message.photo[-1].file_id)
    await state.set_state(AdminStates.waiting_broadcast_buttons)
    
    await message.answer(
        "🔘 Добавить кнопки? Формат:\nТекст1 - ссылка1\nТекст2 - ссылка2\n\nИли нажмите 'Пропустить':",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="⏭ Пропустить", callback_data="skip_buttons")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "skip_buttons", AdminStates.waiting_broadcast_buttons)
async def skip_buttons(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AdminStates.waiting_broadcast_time)
    await callback.message.edit_text(
        "⏰ Отложить рассылку? Введите время в формате:\nДД.ММ.ГГГГ ЧЧ:ММ\n\nИли нажмите 'Отправить сейчас':",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📤 Отправить сейчас", callback_data="send_now")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.message(AdminStates.waiting_broadcast_buttons)
async def process_broadcast_buttons(message: Message, state: FSMContext):
    await state.update_data(broadcast_buttons=message.text)
    await state.set_state(AdminStates.waiting_broadcast_time)
    
    await message.answer(
        "⏰ Отложить рассылку? Введите время в формате:\nДД.ММ.ГГГГ ЧЧ:ММ\n\nИли нажмите 'Отправить сейчас':",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="📤 Отправить сейчас", callback_data="send_now")],
            [InlineKeyboardButton(text="🔙 Отмена", callback_data="admin_back")]
        ])
    )

@router.callback_query(F.data == "send_now")
async def send_broadcast_now(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    await do_broadcast(data, callback.from_user.id)
    await callback.message.edit_text("✅ Рассылка отправлена!")
    await state.clear()

@router.message(AdminStates.waiting_broadcast_time)
async def process_broadcast_time(message: Message, state: FSMContext):
    try:
        scheduled_time = datetime.strptime(message.text, "%d.%m.%Y %H:%M")
        data = await state.get_data()
        
        scheduler.add_job(
            do_broadcast,
            'date',
            run_date=scheduled_time,
            args=[data, message.from_user.id]
        )
        
        await message.answer(f"✅ Рассылка запланирована на {message.text}", reply_markup=admin_menu_kb())
    except Exception as e:
        await message.answer(f"❌ Неверный формат времени! Попробуйте ещё раз.\n{e}")
        return
    
    await state.clear()

async def do_broadcast(data: dict, admin_id: int):
    text = data.get('broadcast_text', '')
    photo = data.get('broadcast_photo')
    buttons_text = data.get('broadcast_buttons')
    
    keyboard = None
    if buttons_text:
        buttons = []
        for line in buttons_text.split('\n'):
            if ' - ' in line:
                btn_text, btn_url = line.split(' - ', 1)
                buttons.append([InlineKeyboardButton(text=btn_text.strip(), url=btn_url.strip())])
        if buttons:
            keyboard = InlineKeyboardMarkup(inline_keyboard=buttons)
    
    users = await get_all_users()
    success = 0
    failed = 0
    
    for user in users:
        if user['is_blocked']:
            continue
        try:
            if photo:
                await bot.send_photo(user['user_id'], photo, caption=text, reply_markup=keyboard)
            else:
                await bot.send_message(user['user_id'], text, reply_markup=keyboard)
            success += 1
        except:
            failed += 1
        await asyncio.sleep(0.05)
    
    try:
        await bot.send_message(admin_id, f"📊 Рассылка завершена!\n✅ Успешно: {success}\n❌ Ошибок: {failed}")
    except:
        pass

# ==================== ЗАПУСК ====================
async def main():
    await init_db()
    scheduler.start()
    logger.info("Bot started!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
