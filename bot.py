import logging
import sqlite3
import os
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import Command
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
import asyncio

BOT_TOKEN = os.getenv("BOT_TOKEN")
API_BASE = "https://www.themealdb.com/api/json/v1/1"

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def init_db():
    conn = sqlite3.connect('favorites.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS favorites (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            meal_id TEXT NOT NULL,
            meal_name TEXT NOT NULL,
            meal_image TEXT,
            UNIQUE(user_id, meal_id)
        )
    ''')
    conn.commit()
    conn.close()

def add_to_favorites(user_id, meal_id, meal_name, meal_image):
    conn = sqlite3.connect('favorites.db')
    cursor = conn.cursor()
    try:
        cursor.execute(
            'INSERT OR IGNORE INTO favorites (user_id, meal_id, meal_name, meal_image) VALUES (?, ?, ?, ?)',
            (user_id, meal_id, meal_name, meal_image)
        )
        conn.commit()
        return cursor.rowcount > 0
    finally:
        conn.close()

def remove_from_favorites(user_id, meal_id):
    conn = sqlite3.connect('favorites.db')
    cursor = conn.cursor()
    cursor.execute('DELETE FROM favorites WHERE user_id = ? AND meal_id = ?', (user_id, meal_id))
    conn.commit()
    conn.close()

def get_favorites(user_id):
    conn = sqlite3.connect('favorites.db')
    cursor = conn.cursor()
    cursor.execute('SELECT meal_id, meal_name, meal_image FROM favorites WHERE user_id = ?', (user_id,))
    results = cursor.fetchall()
    conn.close()
    return results

def is_favorite(user_id, meal_id):
    conn = sqlite3.connect('favorites.db')
    cursor = conn.cursor()
    cursor.execute('SELECT 1 FROM favorites WHERE user_id = ? AND meal_id = ?', (user_id, meal_id))
    result = cursor.fetchone()
    conn.close()
    return result is not None

class SearchStates(StatesGroup):
    waiting_for_query = State()

bot = Bot(token=BOT_TOKEN)
storage = MemoryStorage()
dp = Dispatcher(storage=storage)

def get_main_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔍 Поиск рецептов", callback_data="search")],
        [InlineKeyboardButton(text="⭐ Мои рецепты", callback_data="my_recipes")],
        [InlineKeyboardButton(text="🎲 Случайный рецепт", callback_data="random")]
    ])
    return keyboard

def get_recipe_keyboard(meal_id, user_id):
    is_fav = is_favorite(user_id, meal_id)
    fav_text = "❌ Удалить из избранного" if is_fav else "⭐ В избранное"
    fav_callback = f"remove_{meal_id}" if is_fav else f"add_{meal_id}"
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=fav_text, callback_data=fav_callback)],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")]
    ])
    return keyboard

def get_back_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")]
    ])
    return keyboard

async def search_meals(query):
    async with aiohttp.ClientSession() as session:
        url = f"{API_BASE}/search.php?s={query}"
        async with session.get(url) as response:
            data = await response.json()
            return data.get('meals') or []

async def get_meal_by_id(meal_id):
    async with aiohttp.ClientSession() as session:
        url = f"{API_BASE}/lookup.php?i={meal_id}"
        async with session.get(url) as response:
            data = await response.json()
            meals = data.get('meals')
            return meals[0] if meals else None

async def get_random_meal():
    async with aiohttp.ClientSession() as session:
        url = f"{API_BASE}/random.php"
        async with session.get(url) as response:
            data = await response.json()
            meals = data.get('meals')
            return meals[0] if meals else None

def format_recipe(meal):
    name = meal.get('strMeal', 'Без названия')
    category = meal.get('strCategory', 'Не указано')
    area = meal.get('strArea', 'Не указано')
    instructions = meal.get('strInstructions', 'Инструкции отсутствуют')
    ingredients = []
    for i in range(1, 21):
        ingredient = meal.get(f'strIngredient{i}')
        measure = meal.get(f'strMeasure{i}')
        if ingredient and ingredient.strip():
            if measure and measure.strip():
                ingredients.append(f"• {measure.strip()} {ingredient.strip()}")
            else:
                ingredients.append(f"• {ingredient.strip()}")
    ingredients_text = "\n".join(ingredients) if ingredients else "Не указаны"
    if len(instructions) > 1500:
        instructions = instructions[:1500] + "..."
    text = f"🍽 <b>{name}</b>\n\n📁 Категория: {category}\n🌍 Кухня: {area}\n\n📝 <b>Ингредиенты:</b>\n{ingredients_text}\n\n👨‍🍳 <b>Инструкции:</b>\n{instructions}"
    return text

@dp.message(Command("start"))
async def cmd_start(message: types.Message, state: FSMContext):
    await state.clear()
    await message.answer(
        f"👋 Привет, {message.from_user.first_name}!\n\nЯ бот для поиска рецептов 🍳\n\nВыбери действие:",
        reply_markup=get_main_keyboard()
    )

@dp.callback_query(F.data == "main_menu")
async def main_menu(callback: types.CallbackQuery, state: FSMContext):
    await state.clear()
    try:
        await callback.message.delete()
    except:
        pass
    await callback.message.answer(
        "🏠 Главное меню\n\nВыбери действие:",
        reply_markup=get_main_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "search")
async def search_start(callback: types.CallbackQuery, state: FSMContext):
    await state.set_state(SearchStates.waiting_for_query)
    try:
        await callback.message.delete()
    except:
        pass
    await callback.message.answer(
        "🔍 <b>Поиск рецептов</b>\n\nВведите название блюда на английском языке:\n(например: chicken, pasta, salad, cake)",
        parse_mode="HTML",
        reply_markup=get_back_keyboard()
    )
    await callback.answer()

@dp.message(SearchStates.waiting_for_query)
async def process_search(message: types.Message, state: FSMContext):
    query = message.text.strip()
    await message.answer("🔍 Ищу рецепты...")
    meals = await search_meals(query)
    if not meals:
        await message.answer(
            f"😔 По запросу '<b>{query}</b>' ничего не найдено.\n\nПопробуйте другой запрос на английском языке.",
            parse_mode="HTML",
            reply_markup=get_back_keyboard()
        )
        return
    keyboard_buttons = []
    for meal in meals[:5]:
        meal_id = meal['idMeal']
        meal_name = meal['strMeal']
        if len(meal_name) > 40:
            meal_name = meal_name[:37] + "..."
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"🍽 {meal_name}", callback_data=f"view_{meal_id}")
        ])
    keyboard_buttons.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    await message.answer(
        f"✅ Найдено рецептов: {len(meals)}\n\nВыберите рецепт для просмотра:",
        reply_markup=keyboard
    )
    await state.clear()

@dp.callback_query(F.data.startswith("view_"))
async def view_recipe(callback: types.CallbackQuery):
    meal_id = callback.data.replace("view_", "")
    meal = await get_meal_by_id(meal_id)
    if not meal:
        await callback.answer("❌ Рецепт не найден", show_alert=True)
        return
    text = format_recipe(meal)
    image_url = meal.get('strMealThumb')
    try:
        await callback.message.delete()
    except:
        pass
    if image_url:
        try:
            if len(text) > 1024:
                name = meal.get('strMeal', 'Рецепт')
                category = meal.get('strCategory', '')
                area = meal.get('strArea', '')
                short_caption = f"🍽 <b>{name}</b>\n📁 {category} | 🌍 {area}"
                await callback.message.answer_photo(photo=image_url, caption=short_caption, parse_mode="HTML")
                await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
            else:
                await callback.message.answer_photo(photo=image_url, caption=text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
        except:
            await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
    else:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
    await callback.answer()

@dp.callback_query(F.data == "random")
async def random_recipe(callback: types.CallbackQuery):
    await callback.answer("🎲 Выбираю случайный рецепт...")
    meal = await get_random_meal()
    if not meal:
        try:
            await callback.message.delete()
        except:
            pass
        await callback.message.answer("❌ Не удалось получить рецепт. Попробуйте позже.", reply_markup=get_back_keyboard())
        return
    meal_id = meal['idMeal']
    text = format_recipe(meal)
    image_url = meal.get('strMealThumb')
    try:
        await callback.message.delete()
    except:
        pass
    if image_url:
        try:
            if len(text) > 1024:
                name = meal.get('strMeal', 'Рецепт')
                category = meal.get('strCategory', '')
                area = meal.get('strArea', '')
                short_caption = f"🍽 <b>{name}</b>\n📁 {category} | 🌍 {area}"
                await callback.message.answer_photo(photo=image_url, caption=short_caption, parse_mode="HTML")
                await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
            else:
                await callback.message.answer_photo(photo=image_url, caption=text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
        except:
            await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
    else:
        await callback.message.answer(text, parse_mode="HTML", reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))

@dp.callback_query(F.data.startswith("add_"))
async def add_favorite(callback: types.CallbackQuery):
    meal_id = callback.data.replace("add_", "")
    meal = await get_meal_by_id(meal_id)
    if not meal:
        await callback.answer("❌ Ошибка", show_alert=True)
        return
    added = add_to_favorites(callback.from_user.id, meal_id, meal['strMeal'], meal.get('strMealThumb', ''))
    if added:
        await callback.answer("⭐ Добавлено в избранное!")
    else:
        await callback.answer("Уже в избранном")
    try:
        await callback.message.edit_reply_markup(reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
    except:
        pass

@dp.callback_query(F.data.startswith("remove_"))
async def remove_favorite(callback: types.CallbackQuery):
    meal_id = callback.data.replace("remove_", "")
    remove_from_favorites(callback.from_user.id, meal_id)
    await callback.answer("❌ Удалено из избранного")
    try:
        await callback.message.edit_reply_markup(reply_markup=get_recipe_keyboard(meal_id, callback.from_user.id))
    except:
        pass

@dp.callback_query(F.data == "my_recipes")
async def my_recipes(callback: types.CallbackQuery):
    favorites = get_favorites(callback.from_user.id)
    try:
        await callback.message.delete()
    except:
        pass
    if not favorites:
        await callback.message.answer("📭 У вас пока нет избранных рецептов.\n\nНайдите рецепт и нажмите '⭐ В избранное'", reply_markup=get_back_keyboard())
        await callback.answer()
        return
    keyboard_buttons = []
    for meal_id, meal_name, _ in favorites:
        if len(meal_name) > 40:
            meal_name = meal_name[:37] + "..."
        keyboard_buttons.append([InlineKeyboardButton(text=f"🍽 {meal_name}", callback_data=f"view_{meal_id}")])
    keyboard_buttons.append([InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)
    await callback.message.answer(f"⭐ <b>Мои рецепты</b>\n\nВсего сохранено: {len(favorites)}\n\nНажмите на рецепт для просмотра:", parse_mode="HTML", reply_markup=keyboard)
    await callback.answer()

async def main():
    init_db()
    logger.info("Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
