"""Русские названия и описания предметов лута для тех, у которых в stringtable.csv русского текста нет.

В файлах игры у ~600 предметов и название, и описание даны только по-английски (столбец russian = english).
Этот модуль строит оверрайды data/loot_ru_overrides.json: id -> {"n": название, "d": описание}.
build_loot_catalog.py применяет их поверх каталога.

  py -3 tools\\loot_ru.py   (перегенерировать оверрайды из data/loot_catalog.js)
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OVR = ROOT / "data" / "loot_ru_overrides.json"

# ---------- цвета ----------
COLOR_EN = [
    ("navy blue", "тёмно-синий"), ("light blue", "голубой"), ("bright blue", "ярко-синий"),
    ("dark grey", "тёмно-серый"), ("light grey", "светло-серый"), ("dark brown", "тёмно-коричневый"),
    ("blue rock", "сине-серый"), ("red punk", "красный панк"), ("sky blue", "голубой"), ("skyblue", "голубой"),
    ("darkblue", "тёмно-синий"), ("blue dark", "тёмно-синий"), ("dark blue", "тёмно-синий"),
    ("crimson", "малиновый"), ("maroon", "бордовый"), ("lime", "лаймовый"), ("olive", "оливковый"),
    ("khaki", "хаки"), ("tan", "песочный"), ("beige", "бежевый"), ("brown", "коричневый"),
    ("black", "чёрный"), ("blue", "синий"), ("green", "зелёный"), ("grey", "серый"), ("gray", "серый"),
    ("red", "красный"), ("white", "белый"), ("yellow", "жёлтый"), ("orange", "оранжевый"),
    ("pink", "розовый"), ("violet", "фиолетовый"), ("purple", "фиолетовый"), ("camo", "камуфляж"),
    ("flecktran", "флектарн"), ("dubok", "дубок"), ("dpm", "DPM"), ("chernarus", "чернарусский"),
    ("police", "полицейский"), ("cmmg", "CMMG"),
]
COLOR_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c, _ in sorted(COLOR_EN, key=lambda x: -len(x[0]))) + r")\b"
    r"(?:\s+(?:coloured|colored|cloured|colour|colours))?",
    re.I,
)
COLOR_MAP = dict(COLOR_EN)

# суффиксы id -> русский текст (в скобках к названию)
SUFFIX = {
    "navyblue": "тёмно-синий", "lightblue": "голубой", "bluedark": "тёмно-синий", "darkblue": "тёмно-синий",
    "bluenavy": "тёмно-синий", "darkgrey": "тёмно-серый", "lightgrey": "светло-серый", "darkbrown": "тёмно-коричневый",
    "darkbrown": "тёмно-коричневый", "bluerectangles": "синие прямоугольники", "creamsquares": "кремовые квадраты",
    "orangewhitestripes": "оранжевые полосы", "redblackstripes": "красно-чёрные полосы", "blackskull": "чёрный, череп",
    "blackskull": "чёрный, череп", "camopattern": "камуфляжный узор", "greenpattern": "зелёный узор",
    "redpattern": "красный узор", "blackpattern": "чёрный узор", "polkapattern": "горох", "bdu": "BDU",
    "woodland": "Woodland", "menatarms": "MenAtArms", "dull": "тусклый", "shiny": "блестящий",
    "sunburst": "Sunburst", "ttsko": "Ttsko", "mossy": "мшистый", "autumn": "осенний", "summer": "летний",
    "winter": "зимний", "flat": "флэт", "pautrev": "тигровый", "party": "праздничный", "medical": "медицинский",
    "beetcheck": "бордовая клетка", "chernarus": "чернарусский", "gold": "золотой", "bushrag": "кустарник",
    "planeblack": "чёрный", "dark": "тёмный", "cmmgblack": "CMMG, чёрный", "cmmgpink": "CMMG, розовый",
    "blueWithdots": "синий, в точку", "bluewithdots": "синий, в точку", "bluecheckbright": "синий, яркая клетка",
}
PATTERN = {"check": "клетка", "checker": "клетка", "skull": "череп", "pattern": "узор", "stripes": "полосы",
           "polka": "горох", "gold": "золотой", "dots": "точки", "withdots": "в точку", "checkbright": "яркая клетка"}

# ---------- названия по префиксу id (до первого '_') ----------
NOUN = {
    "ArmyPouch": "Армейский подсумок", "Attack2Bag": "Рюкзак Attack 2", "Balaclava3Holes": "Балаклава с тремя отверстиями",
    "BalaclavaMask": "Балаклава", "BallisticHelmet": "Баллистический шлем", "Barrel": "Бочка с маслом",
    "BrassKnuckles": "Кастет", "Breeches": "Бриджи", "Bandana": "Бандана", "Bear": "Плюшевый медвежонок",
    "ChildBag": "Детский рюкзак", "BaseballCap": "Бейсболка", "Chemlight": "Химсвет", "CanvasBag": "Холщовая сумка",
    "CanvasPants": "Холщовые брюки", "CanvasPantsMidi": "Холщовые шорты", "DuffelBagSmall": "Небольшой баул",
    "EyeMask": "Маска для сна", "GhillieAtt": "Маскировочная накидка", "GhillieBushrag": "Маскировочный кустарник",
    "GhillieHood": "Маскировочный капюшон", "GhillieSuit": "Маскировочный костюм", "GhillieTop": "Маскировочная куртка",
    "GorkaPants": "Брюки «Горка»", "GorkaEJacket": "Куртка «Горка-Э»", "NBCBoots": "Защитные ботинки NBC",
    "NBCGloves": "Защитные перчатки NBC", "NBCHood": "Защитный капюшон NBC", "NBCPants": "Защитные брюки NBC",
    "NBCJacket": "Защитная куртка NBC", "NBCPack": "Защитный рюкзак NBC", "GulagJacket": "Куртка ГУЛАГ",
    "HipPack": "Поясная сумка", "HunterPants": "Охотничьи брюки", "HuntingJacket": "Охотничья куртка",
    "JumpsuitJacket": "Куртка комбинезона", "JumpsuitPants": "Брюки комбинезона", "Wellies": "Резиновые сапоги",
    "CoyoteBag": "Военный рюкзак Coyote", "MountainBag": "Горный рюкзак", "LinenVest": "Льняной жилет",
    "CargoPants": "Карго-брюки", "M18SmokeGrenade": "Дымовая граната M18", "Hoodie": "Толстовка",
    "ManSuit": "Мужской костюм", "MilitaryBeret": "Военный берет", "MilitaryCap": "Военная кепка",
    "MilitarySweater": "Военный свитер", "MotoHelmet": "Мотошлем", "DarkMotoHelmet": "Мотошлем с тёмным визором",
    "OMNOGloves": "Перчатки OMNO", "SlacksPants": "Классические брюки", "FlatCap": "Кепка-восьмиклинка",
    "JoggingShoes": "Кроссовки для бега", "SkateHelmet": "Шлем для скейтборда", "FirefightersHelmet": "Шлем пожарного",
    "FirefightersPants": "Брюки пожарного", "FirefighterJacket": "Куртка пожарного", "ParamedicJacket": "Куртка парамедика",
    "ParamedicPants": "Брюки парамедика", "SandalsShoes": "Сандалии", "SherpaHat": "Шапка шерпа",
    "ShortJeans": "Джинсовые шорты", "ShortSleeveShirt": "Рубашка с коротким рукавом", "Skirt": "Юбка",
    "Sneakers": "Кеды", "AssaultBag": "Штурмовой рюкзак", "SurgicalGloves": "Хирургические перчатки",
    "MedicalScrubsPants": "Роба: брюки", "MedicalScrubsHat": "Роба: шапочка", "MedicalScrubsShirt": "Роба: рубашка",
    "T56TankerHelmet": "Танкерный шлем Т-56", "BomberJacket": "Лётная куртка-бомбер", "Sweater": "Свитер",
    "WoolCoat": "Шерстяное пальто", "CowboyHat": "Ковбойская шляпа", "TTsKOJacket": "Куртка ТТсКО",
    "TraditionalBoots": "Традиционные ботинки", "TShirt": "Футболка", "USMCJacket": "Куртка USMC",
    "USMCPants": "Брюки USMC", "WomanSuit": "Женский костюм", "WoolGlovesFingerless": "Шерстяные перчатки без пальцев",
    "WorkingGloves": "Рабочие перчатки", "TacticalGloves": "Тактические перчатки", "TacticalShirt": "Тактическая куртка",
    "HikingBoots": "Походные ботинки", "HikingBootsLow": "Низкие походные ботинки", "HikingJacket": "Походная куртка",
    "CombatBoots": "Боевые ботинки", "JungleBoots": "Ботинки для джунглей", "MilitaryBoots": "Военные ботинки",
    "AthleticShoes": "Спортивная обувь", "WorkingBoots": "Рабочие ботинки", "WaterproofBag": "Водонепроницаемый мешок",
    "DryBag": "Гермомешок (драйбэг)", "DirtBikeHelmet": "Шлем для мотокросса", "ZmijovkaCap": "Шапка «Змиевка»",
    "RadarCap": "Шапка «Радар»", "BoonieHat": "Панама (бууни)", "Blouse": "Блуза", "Shirt": "Рубашка",
    "M65Jacket": "Куртка M-65", "HighCapacityVest": "Жилет высокой вместимости", "ConstructionHelmet": "Строительная каска",
    "Headtorch": "Налобный фонарь", "Ushanka": "Ушанка", "Raincoat": "Дождевик", "QuiltedJacket": "Стёганая куртка",
    "PressVest": "Жилет прессы", "BeanieHat": "Вязаная шапка (бини)", "Jeans": "Джинсы", "Derringer": "Деринджер",
    "TrackSuitJacket": "Спортивная куртка", "TrackSuitPants": "Спортивные брюки", "TaloonBag": "Рюкзак Taloon",
    "AliceBag": "Рюкзак Alice", "NurseDress": "Платье медсестры", "MiniDress": "Мини-платье", "UKAssVest": "Жилет UK",
    "PlateCarrierHolster": "Бронежилет с кобурой", "PlateCarrierPouches": "Бронежилет с подсумками",
    "PlateCarrierVest": "Бронежилет", "Scrubs": "Роба", "BomberJackets": "Лётная куртка",
    "Bear": "Плюшевый медвежонок", "Pajka": "Пайка", "Blaze": "Blaze", "Balaclava": "Балаклава",
}

# полные названия (оружие, предметы без общего префикса)
FULL = {
    "Aug": "AUG", "AugShort": "AUG укороченный", "B95": "Blaze", "Binoculars": "Бинокль", "Colt1911": "Кольт 1911",
    "CombinationLock4": "Кодовый замок 4", "CZ527": "CR-527", "CZ527_Woodland": "CR-527 (Woodland)",
    "CZ550": "CR-550 Savanna", "CZ61": "CR-61 Skorpion", "CZ75": "CR-75", "Deagle": "Deagle",
    "Deagle_Gold": "Deagle (золотой)", "DigitalCodeLock": "Цифровой кодовый замок", "FAL": "LAR", "FAMAS": "LE-MAS",
    "FNX45": "FX-45", "Glock19": "Mlock-91", "KazuarOptic": "Оптика Kazuar", "Longhorn": "Longhorn", "M14": "DMR",
    "M16A2": "M16A2", "M4A1": "M4-A1", "M79": "M79", "MKII": "MK II", "MP5K": "SG5-K", "P1": "P1", "PM73Rak": "RAK-37",
    "PP19": "PP19", "R12": "R12", "Ruger1022": "Спортер 22", "Saiga": "Сайга", "Scout": "Пионер",
    "Scout_Chernarus": "Пионер (Чернарусь)", "SSG82": "SSG 82", "UMP45": "USG-45", "Winchester70": "M70 Tundra",
    "Zagorky": "Загорки", "WineBottle": "Бутылка вина", "Plastic_Explosive": "Пластиковая взрывчатка",
    "NylonKnifeSheath": "Ножны нейлоновые", "Mag_AK74_45Rnd": "Магазин AK-74 (45 патр.)",
    "Mag_IJ70_8Rnd": "Магазин ИЖ-70 (8 патр.)", "Mag_PM73_15Rnd": "Магазин ПМ-73 (15 патр.)",
    "Mag_PM73_25Rnd": "Магазин ПМ-73 (25 патр.)", "Mag_STANAG_60Rnd": "Магазин STANAG (60 патр.)",
    "CombinationLock4": "Кодовый замок 4", "Scout": "Пионер", "Pajka": "Пайка",
}

# ---------- описания: подстрока (латиница, без знаков) -> русский текст без цвета ----------
DESC_RULES = [
    ("wide-brim hat used by many", "Широкополая армейская шляпа с креплениями для веток и травы, служит маскировкой."),
    ("head-hugging piece of headgear", "Тёплая вязаная шапка из шерсти или синтетики, также известна как вязаная шапка (бини)."),
    ("Highly compressible puffer", "Сверхлёгкая компрессируемая пуховая куртка с утеплителем ParadaTeplo, сохраняет тепло и во влажную погоду. Манжеты и подол стягиваются, куртка убирается в собственный карман."),
    ("Pants designed for more formal", "Брюки для официальных встреч, строже повседневных."),
    ("motocross helmet with attachable parts", "Шлем для мотокросса со съёмными элементами."),
    ("protective helmet with dark visor", "Защитный мотошлем с тёмным визором: жёсткая оболочка из стекловолокна с кевларом и толстая подкладка из ткани и пены."),
    ("protective helmet worn by motorcycle", "Защитный мотошлем: жёсткая оболочка из стекловолокна с кевларом и толстая подкладка из ткани и пены."),
    ("simple jacket constructed from breathable", "Простой дождевик из дышащих водоотталкивающих тканей с капюшоном и расширенным воротником, защищает от дождя."),
    ("polyester baseball cap", "Бейсболка из полиэстера с изогнутым козырьком. Защищает глаза от солнца. Универсальный размер."),
    ("flight jacket, bomber jacket", "Лётная куртка-бомбер из лётного нейлона с биркой-спецификацией. Два косых кармана спереди, два внутренних и карман на молнии с держателями для ручек на левом рукаве."),
    ("common long sleeved, button up", "Обычная рубашка с длинным рукавом на пуговицах, из полиэстера и хлопка, для верхней части тела."),
    ("type of helmet predominantly used in workplace", "Строительная каска: защищает голову от падающих предметов, ударов, мусора, плохой погоды и поражения током."),
    ("Balaclava is also known as a ski mask", "Балаклава (лыжная маска) открывает только часть лица."),
    ("Comfortable and warm", "Тёплое шерстяное платье: уютное и привлекательное."),
    ("Denim trousers, also known as jeans", "Джинсы: повседневные брюки из денима, популярные с 1950-х годов."),
    ("Making use of an adjustable drawstring hood", "Толстовка с регулируемым капюшоном на шнурке, молнией и большим передним карманом, защищает от непогоды."),
    ("bag which seals in a watertight manner", "Гермомешок для водного туризма и экстремальных видов спорта, из водонепроницаемой ткани, защищает вещи от воды."),
    ("traditional Chernarussian headwear", "Традиционный чернарусский головной убор для прохладной или ветреной погоды. Название «Змиевка» связано с узором в виде змеи (zmije — змея)."),
    ("warm hat that covers most of the head", "Тёплая шапка, закрывает большую часть головы, включая уши и лоб."),
    ("self-contained, short-term light-source", "Химический источник света одноразового действия: прозрачная трубка с реагентами, светит за счёт хемилюминесценции без внешнего питания."),
    ("durable leather boot, largely worn", "Прочный кожаный ботинок для промышленных рабочих: утеплённый воротник, толстая резиновая подошва и стальной носок."),
    ("leather and canvas boot, similar to a military", "Ботинок из кожи и холста, похож на военный: фиксирует голеностоп и защищает ноги на пересечённой местности."),
    ("type of combat boots designed for use in jungle", "Боевые ботинки для джунглей и жары: вентиляционные отверстия в подъёме и холщовый верх для отвода влаги."),
    ("all-terrain shoe with a durable rubber", "Универсальная обувь для любой местности: прочная резиновая подошва и лёгкий верх из синтетики и сетки."),
    ("flat cap. Never gets out of style", "Кепка-восьмиклинка. Никогда не выходит из моды."),
    ("shoes designed for casual running", "Обувь для бега трусцой: прочная резиновая подошва и лёгкий верх из синтетики и сетки."),
    ("skate helmet hardshell", "Шлем для скейтборда: жёсткая оболочка из ABS, внутри пенный EPS-слой, поглощающий удары. Защита без лишнего веса."),
    ("Casual jacket intended for comfort", "Повседневная спортивная куртка для удобства и занятий спортом, один из самых распространённых предметов гардероба."),
    ("Casual trousers intended for comfort", "Повседневные спортивные брюки для удобства и занятий спортом, один из самых распространённых предметов гардероба."),
    ("Cheap, slightly unfashionable but extremely", "Дешёвые, немного немодные, но очень удобные брюки из холста."),
    ("Cheap, slightly unfashionable but very comfortable short", "Дешёвые, немного немодные, но очень удобные короткие брюки (шорты) из холста."),
    ("Designed to be worn by soldiers during combat", "Военные ботинки для боя: сцепление, устойчивость голеностопа и защита стопы на пересечённой местности."),
    ("Loosely cut pants suitable for tough work", "Свободные карго-брюки для тяжёлой работы на улице: множество карманов на каждой штанине и чёрный нейлоновый ремень."),
    ("Sneakers are shoes primarily designed", "Кеды: обувь для спорта, со временем стала повседневной."),
    ("wool coat keeps you looking classy", "Шерстяное пальто: стильно и тепло."),
    ("blouse is a loose-fitting upper garment", "Свободная блуза: верхняя одежда, которую раньше носили рабочие, крестьяне, художники, женщины и дети."),
    ("lightweight jacket used by the military", "Лёгкая военная ветро- и влагозащитная куртка с двумя большими передними карманами, двумя карманами на рукавах и застёжками-липучками на манжетах."),
    ("lightweight jacket that is wind proof", "Лёгкая ветро- и влагозащитная куртка с двумя большими передними карманами, двумя карманами на рукавах и застёжками-липучками на манжетах."),
    ("useful pattern bandana", "Полезная бандана, которую можно повязать на лицо или голову как маску или головной убор."),
    ("versatile boot featuring a toe guard", "Универсальный ботинок с защитой носка и прочной резиновой подошвой, промежуточный между походным ботинком и кроссовком."),
    ("working gloves able to withstand rough", "Рабочие перчатки, выдерживают грубую работу."),
    ("Constructed using heavy-duty fabrics", "Тактический жилет из прочных тканей с регулируемыми ремнями и подсумками для всего необходимого солдату на несколько дней."),
    ("Designed to be used all day", "Лёгкий рюкзак на весь день с мягкими лямками, удобно держит любой груз."),
    ("Large and hard-wearing", "Большие прочные резиновые сапоги до колена, защищают ноги во влажную погоду."),
    ("Large mountaineering backpack", "Большой горный рюкзак из высокотехнологичных материалов. Светоотражающие вставки видны в тумане и темноте."),
    ("Thick sweater made out of wool", "Толстый шерстяной свитер с длинными рукавами, можно стирать в машине. Очень тёплый, но быстро промокает от влаги."),
    ("cowboy hat provides you", "Ковбойская шляпа: добавляет стиля и защищает глаза от солнца."),
    ("Upper part of military issued Gorka E", "Верхняя часть военной формы «Горка-Э» из тёплых гибких материалов."),
    ("M-65 Field Jacket is a popular", "Полевая куртка M-65: популярная армейская куртка США по стандарту MIL-C-43455J. Два больших боковых кармана и два средних нагрудных."),
    ("classic Russian hat made from", "Классическая русская ушанка из крашеного меха с наушниками, защищает от холода. Также известна как шапка охотника."),
    ("cute and cuddly", "Милый мягкий плюшевый медвежонок: сделает детей счастливыми и тёплыми, устоять перед его объятиями невозможно."),
    ("cute small children", "Милый маленький школьный рюкзак: не очень вместительный, зато делает вас звездой класса."),
    ("bag which is 100% waterproof", "Водонепроницаемая сумка (100%): защищает содержимое от пыли, песка, грязи и воды."),
    ("tactical gloves are designed", "Тактические перчатки: защищают руки и сохраняют ловкость пальцев."),
    ("lightweight military backpack with a lot", "Лёгкий военный рюкзак с множеством карманов."),
    ("standard issue of Chernarus Firefighting", "Стандартный шлем пожарных Чернарусии: защищает от жара, воды и травм головы."),
    ("Scrubs are the shirts", "Медицинская роба (скрабы): рубашка и брюки хирургов. Просты, с минимумом карманов, легко стираются и дёшево заменяются."),
    ("convenient battery powered LED lamp", "Удобный налобный LED-фонарь на батарейках, крепится двумя регулируемыми ремнями."),
    ("highly durable leather lined", "Очень прочный кожаный водостойкий ботинок с подкладкой, защищает стопу и голеностоп на прогулках и в походах."),
    ("combat helmet designed specifically", "Боевой баллистический шлем из арамида с хорошей амортизацией и быстросъёмным креплением."),
    ("Classic nurse dress", "Классическое платье медсестры с множеством карманов."),
    ("media representatives", "Жилет для журналистов: надёжная защита для работы в опасных местах, карманы для инструментов и телефона."),
    ("Large military high capacity backpack", "Большой военный рюкзак высокой вместимости."),
    ("Standard field backpack issued", "Стандартный полевой рюкзак военных Чернарусии."),
    ("Standard field ttsko backpack", "Стандартный полевой рюкзак военных Чернарусии (Ttsko)."),
    ("beret, it has a", "Берет с кокардой. Защита минимальна."),
    ("tactical vest designed to hold as much gear", "Тактический жилет для максимума снаряжения: удобен в движении, защита невелика, зато очень удобен."),
    ("Classic motorcycle ultra-rugged", "Классическая мотокуртка из особо прочной кожи: износостойкая и защитная."),
    ("Derringer is generally the smallest", "Деринджер: самый маленький пригодный пистолет, легко прячется в одежде или небольших контейнерах. Даёт неожиданность и ощутимый урон на короткой дистанции."),
    ("Standard issue of Fire-fighting force uniform", "Стандартная форма пожарных Чернарусии. Защищает от жара и воды."),
    ("Standard issue of paramedic jacket", "Стандартная куртка парамедика Чернарусии."),
    ("Standard issue of Police paramedic", "Стандартные брюки полицейского парамедика."),
    ("Three colour camouflage Soviet", "Трёхцветная камуфляжная советская полевая куртка с большими грузовыми карманами."),
    ("weapon used in hand-to-hand combat", "Кастет для рукопашного боя: концентрирует удар на малой площади, повышает риск перелома костей."),
    ("Binoculars from Soviet era", "Бинокль советского образца."),
    ("useful polka pattern bandana", "Полезная бандана с узором «горох», которую можно повязать на лицо или голову."),
    ("3d mossy coloured camouflage material", "Маскировочный материал: скрывает очертания различного оружия."),
    ("Mossy coloured camouflage headpiece", "Маскировочный капюшон: разрушает силуэт головы."),
    ("used by the unit stationed at Gorka", "Тактические брюки «Горка», используемые подразделением в Горке, Чернарусь."),
    ("beret, commonly worn by military", "Красный берет, которым военные отмечают принадлежность к части. Защита минимальна."),
    ("lightweight, hard-plate reinforced vest", "Лёгкий бронежилет с жёсткими пластинами: защищает торс и поглощает удары."),
    ("combat helmet in colors of United Nations", "Боевой шлем в расцветке ООН: защищает голову в боевых условиях."),
    ("U.S. Marine Corps' jacket", "Куртка корпуса морской пехоты США по спецификации MCCU, камуфляж MARPAT Digital Woodland."),
    ("U.S. Marine Corps' pants", "Брюки корпуса морской пехоты США по спецификации MCCU, камуфляж MARPAT Digital Woodland."),
]
DESC_RULES_N = [(re.sub(r"[^a-z0-9]", "", k.lower()), v) for k, v in DESC_RULES]

EXTRA = [
    ("skulls", " Узор: черепа."), ("check", " Узор: клетка."), ("red star", " Кокарда: Красная звезда."),
    ("defence force", " Кокарда: Силы обороны Чернарусии."), ("new zealand", " Кокарда: Новая Зеландия."),
    ("united nations", " Кокарда: ООН."), ("un ballistic", " Армии ООН."),
]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def split_color(en: str):
    m = COLOR_RE.search(en)
    if not m:
        return en, ""
    ru = COLOR_MAP[m.group(1).lower()]
    base = (en[:m.start()] + " " + en[m.end():]).strip()
    base = re.sub(r"\s{2,}", " ", base)
    base = re.sub(r"\s+([.,])", r"\1", base)
    base = base.replace("()", "").replace("( )", "")
    return base, ru


def desc_ru(en: str):
    """Русское описание по английскому тексту; None, если правила не нашлись."""
    base, color = split_color(en)
    key = norm(base)
    text = None
    for k, v in DESC_RULES_N:
        if k and k in key:
            text = v
            break
    if text is None:
        return None
    low = en.lower()
    extras = "".join(add for kw, add in EXTRA if kw in low)
    tail = f" Цвет: {color}." if color else ""
    return (text + extras + tail).strip()


def suffix_ru(sfx: str):
    s = sfx.lower()
    if s in SUFFIX:
        return SUFFIX[s]
    for c, ru in sorted(COLOR_EN, key=lambda x: -len(x[0])):
        cs = c.replace(" ", "")
        if s.startswith(cs) and len(s) > len(cs):
            rest = s[len(cs):]
            return f"{ru}, {PATTERN.get(rest, rest)}"
        if s == cs:
            return ru
    return sfx


def name_ru(cid: str, en_name: str):
    if cid in FULL:
        return FULL[cid]
    m = re.match(r"^(NBC[A-Za-z]+?)(Gray|Yellow)$", cid)
    if m:
        return f"{NOUN[m.group(1)]} ({'серые' if m.group(2) == 'Gray' else 'жёлтые'})"
    m = re.match(r"^(RDG2SmokeGrenade)_(Black|White)$", cid)
    if m:
        return f"Дымовая граната RDG-2 ({'чёрная' if m.group(2) == 'Black' else 'белая'})"
    m = re.match(r"^(DressShoes|RidersJacket)_(\w+)$", cid)
    if m:
        base = {"DressShoes": "Классические туфли", "RidersJacket": "Мотокуртка «Райдер»"}[m.group(1)]
        return f"{base} ({suffix_ru(m.group(2))})"
    if "_" in cid:
        pre, sfx = cid.split("_", 1)
        sfx = sfx.replace("_", "")
    else:
        pre, sfx = cid, ""
    if pre in NOUN:
        noun = NOUN[pre]
        if not sfx:
            return noun
        return f"{noun} ({suffix_ru(sfx)})"
    return None


def hatch_name(cid: str):
    m = re.match(r"(Hatchback|Truck)_(\d+)_(?:Door_(\d)_(\d)|Hood|Trunk|Wheel)_?(\w*)", cid)
    if not m:
        return None
    veh = "Хэтчбек" if m.group(1) == "Hatchback" else "Грузовик"
    rest = cid.split("_", 2)[2] if cid.count("_") >= 2 else ""
    part = "колесо" if "Wheel" in cid else "капот" if "Hood" in cid else "багажник" if "Trunk" in cid else \
        f"дверь {m.group(3)}-{m.group(4)}" if m.group(3) else ""
    col = {"BlackRust": "чёрный, ржавый", "BlueRust": "синий, ржавый", "RedRust": "красный, ржавый",
           "GreenRust": "зелёный, ржавый", "OrangeRust": "оранжевый, ржавый"}.get(m.group(5), "")
    return f"{veh} {m.group(2)}: {part}" + (f" ({col})" if col else "")


def build(items):
    out = {}
    missing_d, missing_n = [], []
    for it in items:
        cid, en = it["id"], it.get("n", "")
        if not en or re.search(r"[А-Яа-яЁё]", en):
            continue
        ov = {}
        n_new = hatch_name(cid) or name_ru(cid, en)
        long_en = len(en) > 40 or en.endswith(".")
        if long_en:
            d_new = desc_ru(en)
            if d_new is None:
                missing_d.append((cid, en))
            if n_new:
                ov["n"] = n_new
            else:
                missing_n.append(cid)
                ov["n"] = None
            if d_new:
                ov["d"] = d_new
        else:
            if n_new:
                ov["n"] = n_new
            else:
                missing_n.append(cid)
        d_en = it.get("d", "")
        if d_en and not re.search(r"[А-Яа-яЁё]", d_en):
            d_new = desc_ru(d_en)
            if d_new:
                ov["d"] = d_new
            else:
                missing_d.append((cid, d_en))
                ov["d"] = ""
        if ov:
            out[cid] = ov
    return out, missing_d, missing_n


def is_en(s: str) -> bool:
    """Текст считается английским, если латиницы больше, чем кириллицы."""
    if not s:
        return False
    cyr = len(re.findall(r"[А-Яа-яЁё]", s))
    lat = len(re.findall(r"[A-Za-z]", s))
    return lat > cyr


def build_v2(items):
    out = {}
    missing_d, missing_n = [], []
    for it in items:
        cid, en = it["id"], it.get("n", "")
        d_raw = it.get("d", "")
        name_en, desc_en = is_en(en), is_en(d_raw)
        if not name_en and not desc_en:
            continue
        ov = {}
        if name_en:
            long_en = len(en) > 40 or en.endswith(".")
            n_new = hatch_name(cid) or name_ru(cid, en)
            if n_new:
                ov["n"] = n_new
            else:
                missing_n.append(cid)
            if long_en:
                d_new = desc_ru(en)
                if d_new:
                    ov["d"] = d_new
                else:
                    missing_d.append((cid, en))
                    ov["d"] = ""
        if desc_en and "d" not in ov:
            d_new = desc_ru(d_raw)
            if d_new:
                ov["d"] = d_new
            else:
                missing_d.append((cid, d_raw))
                ov["d"] = ""
        if ov:
            out[cid] = ov
    return out, missing_d, missing_n


if __name__ == "__main__":
    t = (ROOT / "data" / "loot_catalog.js").read_text(encoding="utf-8")
    cat = json.loads(t[t.index("{"):t.rindex("}") + 1])
    ov, miss_d, miss_n = build_v2(cat["items"])
    OVR.write_text(json.dumps(ov, ensure_ascii=False, indent=1), encoding="utf-8")
    print("оверрайдов:", len(ov))
    print("без правила описания:", len(miss_d))
    for c, e in miss_d[:60]:
        print("  D", c, "|", e[:110])
    print("без названия:", len(miss_n))
    for c in miss_n[:60]:
        print("  N", c)
