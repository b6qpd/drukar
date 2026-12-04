"""Built-in word lists (common words) and keyboard layouts for the key heatmap."""

UKRAINIAN = """
і в не на що з я він це та як до але ти за а так ми все у вона його про вони від
мене був вже уже ще коли щоб тільки може бо або якщо також де хто чи там тут тепер
тоді завжди ніколи сьогодні завтра вчора дуже більше менше можна треба потрібно
знати хотіти робити говорити бачити жити думати казати сказати йти прийти мати
дати взяти стати сидіти стояти писати читати слухати працювати любити питати
відповідати шукати знайти чекати пам'ятати розуміти вміти людина люди час рік день
ніч ранок вечір життя рука око голова слово справа місце світ дім будинок місто
країна земля вода хліб робота школа друг сім'я батько син дочка брат сестра дитина
діти жінка чоловік питання сторона кінець початок частина група система держава
закон влада народ війна мир історія думка правда сила новий старий великий малий
маленький добрий гарний поганий перший останній кожен інший весь свій наш ваш
їхній такий який цей той один два три чотири п'ять десять сто тисяча багато мало
разом вперед назад вгору вниз швидко повільно легко важко тихо голосно рано пізно
зараз потім спочатку нарешті знову вдома книга мова пісня море небо сонце вітер
дощ сніг зима весна літо осінь дерево квітка поле ліс гора річка дорога машина
поїзд вікно двері стіл стілець ключ телефон програма клавіатура екран швидкість
помилка точність ситуація організація державний кілька шановний серед дія через
після перед між без для під над біля навколо проти замість себе собі нам вам їм
йому їй нього неї них цього цієї того якого якої тому саме лише навіть просто
справді звичайно мабуть звідки куди чому навіщо скільки котрий жодний ніхто ніщо
щось хтось десь колись завдання рішення розвиток бажання можливість відповідь
допомога приклад причина результат умова рівень процес значення інформація
проблема компанія місяць тиждень година хвилина секунда гроші ціна праця голос
серце душа погляд обличчя очі вухо нога зуб волосся колір білий чорний червоний
зелений синій жовтий теплий холодний гарячий сухий мокрий високий низький довгий
короткий широкий вузький близький далекий легкий важкий важливий головний простий
складний цікавий відомий потрібний вільний сильний слабкий молодий щасливий
веселий сумний спокійний
""".split()

ENGLISH = """
the be of and a to in he have it that for they with as not on she at by this we
you do but from or which one would all will there say who make when can more if
no man out other so what time up go about than into could state only new year
some take come these know see use get like then first any work now may such give
over think most even find day also after way many must look before great back
through long where much should well people down own just because good each those
feel seem how high too place little world very still nation hand old life tell
write become here show house both between need mean call develop under last right
move thing general school never same another begin while number part turn real
leave might want point form off child few small since against ask late home
interest large person end open public follow during present without again hold
govern around possible head consider word program problem however lead system set
order eye plan run keep face fact group play stand increase early course change
help line
""".split()

LANGUAGES = {"ukrainian": UKRAINIAN, "english": ENGLISH}

LAYOUTS = {
    "cyrillic": ["йцукенгшщзхї", "фівапролджє", "ячсмитьбю"],
    "latin": ["qwertyuiop", "asdfghjkl", "zxcvbnm"],
}


def layout_for(words) -> list:
    """Pick the keyboard layout that matches the script of a word list."""
    cyr = lat = 0
    for w in list(words)[:200]:
        for c in w:
            if "Ѐ" <= c <= "ӿ":
                cyr += 1
            elif c.isascii() and c.isalpha():
                lat += 1
    return LAYOUTS["cyrillic" if cyr > lat else "latin"]
