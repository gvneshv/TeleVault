/**
 * Ukrainian (uk) translation strings.
 * Keep keys in sync with en.js - see the note there.
 */

export const uk = {
  "app.wordmark": "TeleVault",
  "app.adminBadge": "Адмін",

  "nav.chats": "Чати",
  "nav.stats": "Статистика",
  "nav.settings": "Налаштування",
  "nav.admin": "Адміністрування",
  "nav.ariaLabel": "Головна навігація",
  "nav.collapse": "Згорнути бічну панель",
  "nav.expand": "Розгорнути бічну панель",

  "common.comingSoon": "Цей розділ ще не готовий.",
  "common.loading": "Завантаження…",
  "common.error": "Щось пішло не так.",
  "common.createArchive": "Створити базу даних архіву",
  "common.pageOf": "Сторінка {page} з {pages}",
  "common.pageOfPrefix": "Сторінка",
  "common.pageOfSuffix": "з",
  "common.jumpToPage": "Перейти до сторінки",
  "common.first": "Перша",
  "common.last": "Остання",
  "common.prev": "Назад",
  "common.next": "Далі",
  "common.type.private": "Приватний",
  "common.type.group": "Група",
  "common.type.supergroup": "Супергрупа",
  "common.type.channel": "Канал",

  "chats.empty": "Ще немає архівованих чатів.",
  "chats.noPreview": "Повідомлень ще немає",
  "chats.mediaPreview": "Медіа",

  "messages.empty": "Повідомлень не знайдено.",
  "messages.noText": "(без тексту)",
  "messages.media.photo": "Фото",
  "messages.media.video": "Відео",
  "messages.media.voice": "Голосове повідомлення",
  "messages.media.audio": "Аудіо",
  "messages.media.document": "Файл",
  "media.show.photo": "Показати фото",
  "media.play.video": "Відтворити відео",
  "media.play.voice": "Відтворити голосове повідомлення",
  "media.play.audio": "Відтворити аудіо",
  "media.open": "Відкрити",
  "media.save": "Зберегти",
  "media.close": "Закрити",
  "media.zoom": "Збільшити фото",
  "media.why.label": "Які файли можна відкрити тут?",
  "media.why.text":
    "TeleVault відкриває в браузері лише PDF і простий текст (.txt, .md, .csv, .log). Інші файли, як-от .xlsx, .docx, .zip чи .html, можна лише зберегти: файл із чату може приховувати скрипт. Збережіть його і відкрийте на своєму пристрої.",
  "media.loading": "Завантаження...",
  "media.loadFailed":
    "Не вдалося завантажити файл. Натисніть кнопку, щоб спробувати ще раз.",
  "media.status.pending": "очікує збереження",
  "media.status.skipped":
    "не збережено (вимкнено або зупинено в налаштуваннях)",
  "media.status.too_large": "завеликий для збереження",
  "media.status.disk_full": "не збережено: досягнуто ліміт сховища",
  "media.status.unavailable": "більше недоступний у Telegram",
  "media.status.failed": "не вдалося зберегти",
  "media.status.replaced": "замінено, не встигнувши зберегти",
  "media.unit.B": "Б",
  "media.unit.KB": "КБ",
  "media.unit.MB": "МБ",
  "media.unit.GB": "ГБ",
  "settings.filesUsage": "Використано сховища: {used} з {limit}",
  "settings.filesStored": "Збережено файлів: {n}.",
  "settings.filesWaiting": "Очікують збереження: {n}.",
  "settings.filesRefused":
    "Не вдалося зберегти: {n} (завеликі, сховище заповнене або збій). Ліміт розміру одного файлу: {max}.",
  "settings.filesRetry": "Спробувати ще раз",
  "settings.filesRetrying": "Додаємо до черги...",
  "settings.filesQueueTitle": "Сховище і черга",
  "settings.devicesLogoutNote":
    "Завершення сеансу пристрою (або всіх інших пристроїв) виходить із Telegram на цьому пристрої. Воно не виходить із TeleVault: ваш вхід у TeleVault окремий і лишається як є.",
  "settings.filesDismiss": "Відхилити",
  "settings.filesDismissed": "Відхилено файлів: {n}.",
  "settings.filesDismissHelp":
    "«Відхилити» прибирає повідомлення «не вдалося зберегти». Нічого не видаляється, а «Спробувати ще раз» і далі ставить ці файли в чергу.",
  "settings.filesShowDismissed": "Показати відхилені ({n})",
  "settings.filesShowDismissedHelp":
    "Переглянути відхилені файли та остаточно пропустити окремі з них.",
  "settings.dismissedTitle": "Відхилені файли",
  "settings.dismissedIntro":
    "Ці файли не вдалося зберегти, і їх відхилено. «Спробувати ще раз» повертає в чергу завантаження кожен файл із цього списку, тож після звільнення місця чи збільшення ліміту лишається лише пропустити непотрібні. «Пропустити назавжди» означає, що «Спробувати ще раз» більше ніколи не поставить цей файл у чергу. Кнопки скасування немає. Щоб повернути такий файл, видаліть збережені дані цього чату й заново зробіть для нього імпорт історії.",
  "settings.dismissedSkip": "Пропустити назавжди",
  "settings.dismissedGoTo": "Перейти",
  "settings.dismissedSkipped": "Пропущено назавжди",
  "settings.dismissedNone": "Відхилених файлів немає.",
  "settings.dismissedShowing": "Показано {shown} з {total} файлів.",
  "settings.dismissedConfirm":
    "Пропустити цей файл назавжди? «Спробувати ще раз» його більше не завантажуватиме. Щоб повернути його пізніше, видаліть збережені дані чату й заново зробіть для нього імпорт історії.",
  "dialog.close": "Закрити",
  "settings.filesRetried": "Файлів повернуто в чергу: {n}.",
  "settings.filesRetryHelp":
    "Файли, які все ще перевищують ліміт, буде відхилено знову.",
  "messages.searchPlaceholder": "Пошук у тексті повідомлень…",

  "deleted.empty": "Видалених повідомлень не знайдено.",
  "deleted.searchPlaceholder": "Пошук у тексті видалених повідомлень…",
  "deleted.noRecord": "Запис про видалення не знайдено.",
  "deleted.actor.channel_admin": "Видалено адміністратором каналу",
  "deleted.actor.self": "Видалили ви",
  "deleted.actor.unknown": "Хто видалив - невідомо",
  "deleted.confidence.channel_admin":
    "Лише адміністратор каналу може видалити допис у каналі - звичайні підписники не можуть видаляти дописи.",
  "deleted.confidence.self":
    "Збережені повідомлення доступні лише вам - ніхто інший їх не бачить, а тим паче не може щось із них видалити.",

  "stats.totalMessages": "Усього повідомлень",
  "stats.totalDeleted": "Видалено",
  "stats.totalEdited": "Змінено",
  "stats.totalChats": "Чатів",
  "stats.totalSenders": "Відправників",
  "stats.archivingSince": "Архівується з",
  "stats.perChatTitle": "Розбивка по чатах",
  "stats.empty": "Даних про чати ще немає.",
  "stats.tableChat": "Чат",
  "stats.tableMessages": "Повідомлень",
  "stats.tableDeleted": "Видалено",
  "stats.tableEdited": "Змінено",
  "stats.tableLastSeen": "Останнє повідомлення",

  "health.statusOk": "Усе добре",
  "health.statusDegraded": "Є проблеми",
  "health.dbReadable": "База даних доступна",
  "health.dbNotSetUp": "Базу даних архіву ще не налаштовано",
  "health.no": "Ні",
  "health.yes": "Так",
  "health.sessionExists": "Сесію Telegram знайдено",
  "health.sessionEnded": "Сесію Telegram завершено",
  "health.sessionEndedHelp":
    "Telegram більше не приймає збережену сесію TeleVault, тому нові повідомлення не архівуються.",
  "health.relink": "Підключити Telegram знову",
  "health.messageCount": "Заархівовано повідомлень",
  "health.unattached": "Базу даних вашого архіву ще не створено.",
  "health.unavailable":
    "Ваш архів тимчасово недоступний. Спробуйте пізніше або зверніться до адміністратора.",
  "health.misconfigured":
    "Посилання на вашу базу даних архіву неправильне, і це неможливо виправити повторною спробою. Негайно зверніться до адміністратора.",
  "health.refresh": "Оновити",

  "theme.toggleLabel": "Змінити тему",
  "lang.selectLabel": "Мова",
  "lang.toggleLabel": "Змінити мову",

  // Backfill additions
  "nav.backfill": "Імпорт історії",

  "backfill.aboutTitle": "Про імпорт історії",
  "backfill.aboutIntro":
    "Архіватор записує лише повідомлення, надіслані під час його роботи. Імпорт історії заповнює прогалину: він проходить наявну історію кожного чату в Telegram і архівує все, чого TeleVault ще не бачив - корисно одразу після першого налаштування або для будь-якого чату, до якого TeleVault приєднався нещодавно.",
  "backfill.disclaimerSession":
    "Для імпорту історії потрібне окреме з'єднання з Telegram. Спершу зупиніть архівацію - Telegram дозволяє лише одну активну сесію одночасно.",
  "backfill.disclaimerDeleted":
    "Повідомлення, видалені ще до того, як чат почав архівуватися, відновити неможливо - API історії Telegram повертає лише ті дані, які існують на даний момент.",
  "backfill.disclaimerEdits":
    "Завантажені повідомлення зберігаються лише в їхньому поточному вигляді. Попередні версії, які були відредаговані до початку архівування, відновити неможливо.",
  "backfill.disclaimerTimer":
    "Повідомлення, які Telegram налаштовує зникати самостійно (таймери автовидалення, одноразові медіа), ніколи не архівуються.",
  "backfill.floodWait":
    "Telegram попросив уповільнитися - очікування {seconds} с. Процес продовжиться сам.",
  "backfill.disclaimerApprox":
    "Прогрес і залишок часу - приблизні оцінки на основі кількості повідомлень у Telegram, а не точні значення.",
  "backfill.disclaimerBackground":
    "Після запуску процес завантаження триває на сервері, навіть якщо ви закриєте цю вкладку чи браузер.",
  "backfill.mediaWarning":
    "Фото, відео, голосові повідомлення та файли теж завантажуються - для повідомлень, які знайде цей імпорт. Це триває довго й займає багато місця на диску: один чат із величезною історією може заповнити весь простір, який дозволено використовувати TeleVault (ліміт на акаунт задає адміністратор сервера), а файли більші за ліміт розміру одного файлу пропускаються. Обирайте чати та те, чи записувати також файли вже заархівованих повідомлень, з огляду на це. Архіватор завантажує файли повільно, по одному, уже після імпорту, тож диск заповнюється годинами чи днями, а не одразу.",
  "backfill.checkingConnection": "Перевірка з'єднання…",
  "backfill.connectionOn": "Архівування зараз підключено",
  "backfill.connectionOff": "Архівування зараз відключено",
  "backfill.blockedNote": "- імпорт історії недоступний, доки воно працює.",
  "backfill.startButton": "Почати імпорт історії",
  "backfill.confirmTitle": "Почати імпорт історії?",
  "backfill.confirmBody":
    "Це заархівує історичні повідомлення для вибраного чату (чатів). Для великих чатів це може зайняти багато часу.",
  "backfill.warningConnectionOn":
    "Схоже, що архіватор досі підключено. Зупиніть його перед запуском імпорту історії.",
  "backfill.chatLabel": "Чат",
  "backfill.chatAll": "Усі чати (крім заблокованих)",
  "backfill.chatGroupPrivate": "Приватні чати",
  "backfill.chatGroupGroups": "Групи",
  "backfill.chatGroupChannels": "Канали",
  "backfill.chatHint":
    "Позначте один чи кілька чатів або залиште позначеним «Усі чати». Для людей, яким ви дали власне ім'я, показано саме його. Заблоковані чати не показуються. Чат, до якого ви приєднались за останні години, може ще не з'явитися в списку - «Усі чати» його включає.",
  "backfill.chatHintUnavailable":
    "Список ваших чатів з'являється приблизно за хвилину після запуску живого архіватора і лише для архіватора, який запускався після цього оновлення. До того можна вибрати лише «Усі чати».",
  "backfill.chatSelected": "Вибрано: {n}",
  "backfill.chatFilter": "Пошук чатів…",
  "backfill.finishedQuick":
    "Імпорт історії завершено - він був надто швидким для індикатора. Новий запуск - перший рядок історії нижче.",
  "backfill.finishedQuickError":
    "Імпорт історії завершився помилкою ще до появи індикатора. Дивіться історію нижче та журнал.",
  "backfill.limitLabel": "Ліміт повідомлень на чат (необов'язково)",
  "backfill.limitPlaceholder": "напр. 500",
  "backfill.confirmStart": "Почати",
  "backfill.modeLabel": "Що отримувати",
  "backfill.modeAll": "Повідомлення та файли",
  "backfill.modeText": "Лише текст",
  "backfill.modeMedia": "Лише файли",
  "backfill.modeHint":
    "«Лише текст» зберігає повідомлення без файлів. «Лише файли» отримує тільки повідомлення з файлами. Які типи файлів зберігати взагалі, налаштовується в Налаштування -> Файли. Якщо після цього оновлення вперше обрати «Повідомлення та файли», один раз буде переглянуто і давнішу історію, тому це триватиме довше й робитиме більше запитів до Telegram.",
  "backfill.cooldownWait":
    "Імпорт історії нещодавно завершився. Щоб не навантажувати Telegram, наступний можна буде запустити через {time}.",
  "backfill.stateRunning": "Виконується",
  "backfill.stateCompleted": "Завершено",
  "backfill.stateCancelled": "Скасовано",
  "backfill.stateError": "Помилка",
  "backfill.chats": "чатів",
  "backfill.checked":
    "Переглянуто повідомлень: {checked} · збережено: {stored}",
  "backfill.eta": "Залишилось приблизно",
  "backfill.cancel": "Скасувати",
  "backfill.historyTitle": "Історія запусків",
  "backfill.noHistory": "Імпортування історії ще не було.",
  "backfill.historyStarted": "Розпочато",
  "backfill.historyStatus": "Статус",
  "backfill.historyChats": "Нових чатів",
  "backfill.historyStored": "Збережено",
  "backfill.historySkipped": "Пропущено",
  "backfill.historyDuration": "Тривалість",
  "backfill.unitHour": "год",
  "backfill.unitMinute": "хв",
  "backfill.unitSecond": "с",

  "common.cancel": "Скасувати",

  "archiver.running": "Архіватор працює",
  "archiver.stopped": "Архіватор зупинено",
  "archiver.starting": "Запуск…",
  "archiver.stopping": "Зупинення…",
  "archiver.startAction": "Запустити",
  "archiver.stopAction": "Зупинити",
  "archiver.confirmStop":
    "Зупинити архіватор? Архівування призупиниться, доки ви не запустите його знову.",

  "error.alreadyRunning": "Він уже запущений.",
  "error.notRunning": "Зараз він не запущений.",
  "error.archiverConnected":
    "Архіватор зараз підключений. Спочатку зупиніть його - імпорт історії та архіватор не можуть використовувати одну сесію Telegram одночасно.",
  "error.backfillRunning":
    "Зараз виконується імпорт історії. Спочатку зупиніть його - він та архіватор не можуть використовувати одну сесію Telegram одночасно.",
  "error.backfillCooldown":
    "Імпорт історії нещодавно завершився. Щоб не навантажувати Telegram, дозволено лише один імпорт за період очікування - спробуйте пізніше.",
  "error.archiveUnattached": "Базу даних вашого архіву ще не створено.",
  "error.archiveUnavailable":
    "Ваш архів тимчасово недоступний. Спробуйте пізніше або зверніться до адміністратора.",
  "error.archiveMisconfigured":
    "Посилання на вашу базу даних архіву неправильне, і це неможливо виправити повторною спробою. Негайно зверніться до адміністратора.",
  "error.telegramNotLinked":
    "Спершу підключіть свій обліковий запис Telegram (Налаштування → Налаштування Telegram).",
  "error.telegramSessionEnded":
    "Telegram завершив сесію TeleVault. Підключіть обліковий запис Telegram знову (Налаштування → Налаштування Telegram).",
  "error.notAdmin": "Ця дія потребує прав адміністратора.",
  "error.dbUnavailable":
    "База даних тимчасово недоступна. Спробуйте пізніше або зверніться до адміністратора.",

  // Auth additions
  "nav.logout": "Вийти",

  "login.subtitle": "Увійдіть у свій архів",
  "login.usernameLabel": "Ім'я користувача",
  "login.passwordLabel": "Пароль",
  "login.submit": "Увійти",
  "login.loggingIn": "Вхід…",
  "login.error": "Щось пішло не так. Спробуйте ще раз.",
  "login.registerPrompt": "Маєте запрошення?",
  "login.registerLink": "Створити акаунт",

  "register.subtitle": "Створення акаунта",
  "register.inviteLabel": "Токен запрошення",
  "register.usernameHint": "3-32 символи: літери, цифри, . _ -",
  "register.usernameLabel": "Ім'я користувача",
  "register.passwordLabel": "Пароль",
  "register.confirmLabel": "Підтвердіть пароль",
  "register.submit": "Створити акаунт",
  "register.creating": "Створення акаунта…",
  "register.error": "Щось пішло не так. Спробуйте ще раз.",
  "register.passwordMismatch": "Паролі не збігаються.",
  "register.loginPrompt": "Вже маєте акаунт?",
  "register.loginLink": "Увійти",

  // Settings tab (web/js/views/settings.js) - lean by design, just links out to the dedicated Telegram/archive setup page below.
  // Хаб налаштувань (плитки + вікно) - див. SHEETS / SETTINGS_GROUPS у views/settings.js.
  "settings.groupTelegram": "Telegram",
  "settings.groupArchived": "Що архівується",
  "settings.groupStorage": "Сховище й очищення",
  "settings.sheetClose": "Закрити",
  "settings.tileLinked": "Підключено",
  "settings.tileNotLinked": "Ще не підключено",
  "settings.tileDevices": "Переглянути й завершити сесії",
  "settings.tileNone": "Поки немає",
  "settings.tileBlocklist": "Не архівується: {n}",
  "settings.tileIgnore": "Активних: {n}",
  "settings.tileFiles": "Зберігається типів: {n} з {total}",
  "settings.tileData": "Безповоротно - спершу прочитайте",
  // Автопрочитання (views/settings.js, api/routes/auto_read.py): єдине налаштування, що діє від імені справжнього акаунта Telegram.
  "settings.autoReadTitle": "Автопрочитання",
  "settings.tileAutoRead": "Чатів: {n}",
  "settings.tileAutoReadOff": "Вимкнено",
  "settings.autoReadWarningTitle":
    "Це діє від імені вашого справжнього акаунта Telegram",
  "settings.autoReadWarning":
    "Архівування лише слухає ваш акаунт. Ця функція автоматично, у фоновому режимі, надсилає дії в Telegram від вашого імені, з вашого власного акаунта. Усе, що вона робить, вважається зробленим вами, і всі наслідки лежать на вашій відповідальності. Чат, позначений прочитаним, залишається прочитаним: вимкнення функції цього не скасовує.",
  "settings.autoReadWhat":
    "Що вона робить: для кожного вибраного нижче чату TeleVault позначає чат прочитаним до його найновішого повідомлення. Перевірка відбувається приблизно раз на хвилину, а також коли надходить нове повідомлення, і кожен чат читається не частіше ніж приблизно раз на хвилину (тож прочитання може настати через одну-дві хвилини після повідомлення). Це те саме, що відкрити чат самому й прочитати всі непрочитані повідомлення: лічильник непрочитаних зникає на всіх ваших пристроях, а позначка прочитаного переходить у кінець чату. Повідомлення, де згадують вас, і реакції на ваші повідомлення залишаються непрочитаними. Працює лише поки запущено архіватор, а також для чатів, які ви не архівуєте.",
  "settings.autoReadWhyNot":
    "Чому деяких чатів немає в списку: обрати можна лише канали, групи та супергрупи. Приватні чати й боти виключено навмисно, бо там прочитання повідомляє співрозмовникові, що ви побачили його повідомлення, а ви цього не обирали. До секретних чатів доступу немає взагалі. Прочитання рознесено в часі, а обрати можна не більше {max} чатів, щоб ваш акаунт не наражався на обмеження Telegram проти зловживань.",
  "settings.autoReadAccept":
    "Я розумію, що це діє від імені мого справжнього акаунта Telegram, і приймаю всі наслідки.",
  "settings.autoReadAgreed": "Ви прийняли ці умови: {date}.",
  "settings.autoReadChats": "Чати для автопрочитання",
  "settings.autoReadSelected": "Вибрано: {n} з {max}",
  "settings.autoReadLockHint": "Позначте прапорець вище, щоб обирати чати.",
  "settings.autoReadNoList":
    "Список ваших чатів ще недоступний. Він з'являється невдовзі після запуску архіватора: запустіть архіватор і відкрийте це вікно знову.",
  "settings.autoReadNoChats":
    "У списку ваших чатів не знайдено каналів чи груп.",
  "settings.autoReadCancel": "Скасувати",
  "settings.autoReadSave": "Зберегти",
  "settings.autoReadSaving": "Збереження…",
  "settings.autoReadSaved": "Збережено.",
  "error.autoReadTermsRequired": "Прийміть умови, перш ніж обирати чати.",
  "error.autoReadChatListUnavailable":
    "Список ваших чатів ще недоступний. Запустіть архіватор і спробуйте за мить.",
  "error.autoReadChatNotAllowed":
    "Автоматично читати можна лише канали й групи з вашого власного списку чатів. Перезавантажте вікно й спробуйте ще раз.",
  "settings.telegramCardTitle": "Підключення Telegram і архів",
  "settings.telegramCardLink": "Відкрити налаштування Telegram",
  "settings.blocklistTitle": "Чати без архівування",
  "settings.blocklistIntro":
    "Повідомлення та редагування в чатах із цього списку більше не архівуються. Усі інші чати, зокрема й будь-який новий, архівуються, доки ви не додасте їх сюди. Уже заархівовані повідомлення залишаються як є. Зміна діє з наступного повідомлення, перезапуск не потрібен. Усе, що надходить, поки чат заблоковано, не зберігається взагалі, тож його не можна відновити, якщо ви пізніше розблокуєте чат.",
  "settings.blocklistChatLabel": "Чат, який більше не архівувати",
  "settings.blocklistPick": "Оберіть чат…",
  "settings.blocklistAdd": "Не архівувати",
  "settings.blocklistAdding": "Блокування…",
  "settings.blocklistRemove": "Архівувати знову",
  "settings.blocklistRemoving": "Розблокування…",
  "settings.blocklistEmpty": "Жоден чат не заблоковано - архівуються всі чати.",
  "settings.blocklistNoChats": "Поки що немає заархівованих чатів для вибору.",
  "settings.blocklistShowAll": "Показати всі заблоковані чати ({n})",
  "settings.blocklistHide": "Сховати заблоковані чати",
  "settings.blocklistBlocked": "Чат заблоковано.",
  "settings.blocklistUnblocked": "Чат знову архівується.",
  "settings.blocklistUnnamed": "Чат без назви",
  "settings.blocklistBlockedOn": "Заблоковано",
  "settings.ignoreTitle": "Правила ігнорування",
  "settings.ignoreIntro":
    "Повідомлення, текст якого містить одну з цих фраз, не архівується. Фраза може стояти будь-де в тексті, великі й малі літери не мають значення, а решта має: закінчення слів, написання та пробіли («тривога» і «тревога» - різні фрази). Перевіряється лише текст повідомлення, тож фото чи файл із підписом архівуються, як і раніше. Правило стосується лише нових повідомлень і редагувань: те, що вже заархівовано, залишається, а проігнороване не зберігається взагалі, тому його не можна відновити. Зміна діє з наступного повідомлення, перезапуск не потрібен.",
  "settings.ignoreShowAll": "Показати всі правила ({n})",
  "settings.ignoreHide": "Сховати правила",
  "settings.ignoreAdded": "Правило додано.",
  "settings.ignoreRemoved": "Правило видалено.",
  "settings.ignoreEditsLabel": "Як правила впливають на редагування",
  "settings.ignoreEditsDropped":
    "Якщо новий текст відредагованого повідомлення підпадає під правило, редагування відкидається: в архіві лишається остання версія, яка там уже була, а саме редагування до історії повідомлення не додається.",
  "settings.ignoreEditsRevived":
    "Якщо повідомлення було проігноровано, а потім відредаговане так, що більше не підпадає під правило, воно архівується відтоді як нове повідомлення з позначкою «відредаговано». Його попередній текст ніколи не зберігався, тож історія починається з цього редагування.",
  "settings.ignorePatternLabel": "Фраза, яку ігнорувати",
  "settings.ignorePatternPlaceholder": "наприклад, ОГОЛОШЕНА ПОВІТРЯНА ТРИВОГА",
  "settings.ignoreScopeLegend": "Де застосовувати",
  "settings.ignoreScopeAllChats": "У всіх чатах",
  "settings.ignoreScopeSelected": "Лише в обраних чатах",
  "settings.ignoreFilterPlaceholder": "Пошук чатів…",
  "settings.ignoreNoChats":
    "Поки що немає заархівованих чатів для вибору, тому правило можна застосувати лише до всіх чатів.",
  "settings.ignoreAdd": "Додати правило",
  "settings.ignoreAdding": "Додавання…",
  "settings.ignoreRemove": "Видалити",
  "settings.ignoreRemoving": "Видалення…",
  "settings.ignoreEmpty":
    "Правил поки немає - жодне повідомлення не ігнорується.",
  "settings.ignoreScopeAll": "Усі чати",
  "settings.ignoreScopeChats": "Чати",
  "settings.ignoreMore": "та ще {n}",
  "settings.ignoreAddedOn": "Додано",
  "settings.retentionTitle": "Автоматичне очищення",
  "settings.retentionIntro":
    "Раз на добу видаляє збережені повідомлення, надіслані понад вибрану кількість місяців тому. Вимкнено, доки ви не ввімкнете. Видалення не можна скасувати, тому спершу завжди показується, скільки повідомлень буде видалено. Працює лише поки запущений архіватор. Ваші чати, список чатів, що не архівуються, правила ігнорування та ваші власні імена для людей не зачіпаються.",
  "settings.retentionOff": "Автоматичне очищення вимкнено.",
  "settings.retentionOn":
    "Увімкнено: повідомлення, надіслані понад {months} міс. тому, видаляються.",
  "settings.retentionNeverRan":
    "Ще не запускалося (запускається, поки працює архіватор).",
  "settings.retentionLastRun":
    "Останній запуск: {when}, видалено повідомлень: {n}.",
  "settings.retentionBlocked":
    "Зупинено {when}: було б видалено значно більше повідомлень, ніж очікувалося, тож нічого не видалено. Перевірте попередній перегляд нижче й збережіть знову, щоб продовжити.",
  "settings.retentionFailed":
    "Останній запуск ({when}) завершився помилкою; його буде повторено пізніше.",
  "settings.retentionMonthsLabel": "Видаляти повідомлення старші за (місяців)",
  "settings.retentionKeepDeleted":
    "Залишати повідомлення, видалені в Telegram, під час очищення",
  "settings.retentionPreview": "Переглянути",
  "settings.retentionPreviewing": "Підрахунок…",
  "settings.retentionNothing": "Зараз нічого не буде видалено.",
  "settings.retentionWould":
    "Буде видалено {count} із {total} збережених повідомлень (надіслані між {from} і {to}). Це не можна скасувати.",
  "settings.retentionTurnOn": "Увімкнути",
  "settings.retentionSave": "Зберегти зміни",
  "settings.retentionSaving": "Збереження…",
  "settings.retentionTurnOff": "Вимкнути",
  "settings.retentionTurningOff": "Вимкнення…",
  "settings.retentionConfirm":
    "Увімкнути автоматичне очищення? Приблизно {count} повідомлень, надісланих понад {months} міс. тому, буде видалено остаточно, а далі щодоби - старіші. Скасувати не можна.",
  "settings.retentionSaved":
    "Збережено. Очищення почнеться протягом хвилини, поки працює архіватор.",
  "settings.retentionTurnedOff":
    "Вимкнено. Автоматично більше нічого не видалятиметься.",
  "settings.retentionOutdated":
    "Архів змінився: тепер було б видалено {actual} повідомлень - більше, ніж ви підтвердили. Перегляньте знову.",
  "settings.filesTitle": "Файли",
  "settings.filesIntro":
    "Які види файлів зберігаються на диску цього сервера - для нових повідомлень і для кожного імпорту історії. Вимкнений вид усе одно позначається в чаті («Фото»), але сам файл не завантажується. Якщо знову ввімкнути вид, файли, які були притримані, теж буде завантажено. Уже збережені файли це не видаляє.",
  "settings.filesKind.photo": "Фото",
  "settings.filesKind.video": "Відео",
  "settings.filesKind.voice": "Голосові повідомлення",
  "settings.filesKind.audio": "Аудіо та музика",
  "settings.filesKind.document": "Інші файли (документи)",
  "settings.filesKind.text": "Текст повідомлень",
  "settings.filesTextOff":
    "Текст вимкнено: нові повідомлення записуються без слів. Хто написав, коли і в якому чаті — як і раніше зберігається, так само як позначки про файли, редагування та видалення, але видалене повідомлення вже не можна буде показати як текст. Це стосується лише нових повідомлень: уже збережений текст лишається, а те, що не збережено, не повернеться, якщо знову ввімкнути цей пункт.",
  "settings.filesNoneAtAll":
    "Нічого не вибрано: записуватиметься лише хто написав, коли і в якому чаті.",
  "settings.filesNone":
    "Нічого не вибрано: зберігатиметься лише текст повідомлень.",
  "settings.filesSave": "Зберегти",
  "settings.filesSaving": "Збереження…",
  "settings.filesSaved": "Збережено.",
  "settings.filesSavedQueued":
    "Файли, які раніше відклали ({n}) через вимкнений тип, резервне копіювання лише тексту чи «Зупинити збереження», тепер буде завантажено.",
  "settings.filesSavedSkipped":
    "Файли, що чекали ({n}), завантажуватись не будуть.",
  "settings.filesArchiverOn":
    "Архіватор зберігає файли по одному і неквапливо, і лише поки він працює. Зараз він працює.",
  "settings.filesArchiverOff":
    "Архіватор зупинено, тому файли зараз не зберігаються. Запустіть його кнопкою на бічній панелі. Файли, що чекають, збережуться після запуску.",
  "settings.filesProgress":
    "Файли зберігаються у фоні. Ця сторінка оновлюється сама приблизно кожні 30 секунд.",
  "settings.filesLoaderLabel": "Зберігаємо файли",
  "settings.filesDone": "Завершено: жоден файл більше не чекає.",
  "settings.filesDoneRefused":
    "Завершено: жоден файл більше не чекає, але деякі не вдалося зберегти (див. вище).",
  "settings.filesStop": "Зупинити збереження",
  "settings.filesStopping": "Зупиняємо…",
  "settings.filesStopHelp":
    "Прибирає файли, що чекають, з черги. Файл, який завантажується просто зараз, буде дозавантажено. Щоб повернути їх у чергу, натисніть «Зберегти» вище.",
  "settings.filesStopped":
    "Файли, що чекали ({n}), прибрано з черги. Натисніть «Зберегти» вище, щоб повернути їх у чергу.",
  "settings.dataTitle": "Видалити всі збережені дані",
  "settings.dataIntro":
    "Очищає архів: усі збережені повідомлення (з історією редагувань і копіями видалених), усі чати та людей, яких бачив архів. Залишаються: список чатів без архівування, ваші власні імена людей і відомість, якому акаунту належить цей архів. Нові повідомлення надалі зберігаються як зазвичай. Це неможливо скасувати. Ваш акаунт TeleVault не видаляється.",
  "settings.dataClear": "Видалити всі збережені дані",
  "settings.dataClearing": "Видалення…",
  "settings.dataConfirmPhrase": "ВИДАЛИТИ ВСЕ",
  "settings.dataConfirm":
    "Це назавжди видалить усі повідомлення, чати та історію редагувань, збережені у вашому архіві. Скасувати неможливо. Ваші налаштування та власні імена людей залишаться.",
  "settings.dataCleared":
    "Готово. Видалено повідомлень: {messages}. Видалено чатів: {chats}.",
  "settings.devicesTitle": "Пристрої Telegram",
  "settings.devicesIntro":
    "Усі пристрої, на яких виконано вхід в ваш акаунт Telegram - той самий список, що в Налаштування → Пристрої самого Telegram. Щоразу, коли ви підключаєте TeleVault, додається новий запис, тож старі можуть накопичуватися. Щоб завантажити список, TeleVault ненадовго підключається до Telegram, тому спершу зупиніть архіватор та імпорт історії.",
  "settings.devicesLoad": "Показати мої пристрої",
  "settings.devicesRefresh": "Оновити",
  "settings.devicesEmpty": "Telegram не повернув жодного пристрою.",
  "settings.deviceThisSession": "TeleVault (ця сесія)",
  "settings.deviceSignedIn": "Вхід виконано",
  "settings.deviceLastActive": "Остання активність",
  "settings.deviceEnd": "Завершити сеанс",
  "settings.deviceEnding": "Завершення…",
  "settings.deviceUnnamed": "Невідомий пристрій",
  "settings.deviceEndConfirm":
    "Завершити сеанс «{device}»? Його буде виведено з вашого акаунта Telegram, і доведеться входити знову.",
  "settings.devicesEndOthers": "Завершити всі інші сеанси",
  "settings.devicesEndOthersConfirm":
    "Завершити всі сеанси, крім власного сеансу TeleVault? Усі інші ваші пристрої (телефони, комп'ютери, інші застосунки) буде виведено з Telegram, і на них доведеться входити знову.",

  // telegram-setup.html - виділена сторінка першого запуску
  "tgSetup.pageTitle": "Налаштування Telegram",
  "tgSetup.pageSubtitle":
    "Два кроки: підключіть акаунт Telegram для архівування, потім створіть базу даних для зберігання.",
  "tgSetup.telegramTitle": "Підключіть свій акаунт Telegram",
  "tgSetup.telegramStatusChecking": "Перевірка стану підключення Telegram…",
  "tgSetup.telegramIntro":
    "TeleVault архівує повідомлення, використовуючи ваші власні API-дані Telegram, а не спільний застосунок - це повністю відокремлює ліміти та доступ вашого акаунта від інших.",
  "tgSetup.apiIdLabel": "API ID",
  "tgSetup.apiHashLabel": "API hash",
  "tgSetup.guideIntro":
    "Вам потрібні API ID та API hash від самого Telegram. Це займе кілька хвилин:",
  // Назви елементів на сторінці Telegram (API development tools, App title, Short name, Save changes) навмисно лишаються англійською -
  // саме їх користувач шукає на сторінці перед очима.
  "tgSetup.guideStep1":
    "Відкрийте {siteLink} і увійдіть за номером телефону вашого акаунта Telegram. Telegram надішле код підтвердження - введіть його там.",
  "tgSetup.guideStep2":
    "Після входу оберіть {appsLink}. Інші пункти (вийти, видалити акаунт) ігноруйте.",
  "tgSetup.guideStep3":
    'Заповніть поля "App title" і "Short name" - підійде будь-що, це лише підписи для вас. Решту полів залиште як є.',
  "tgSetup.guideStep4": 'Натисніть "Save changes".',
  "tgSetup.guideStep5":
    "Скопіюйте api_id та api_hash з тієї сторінки у поля нижче.",
  "tgSetup.credentialsStoredNote":
    "Зберігається зашифровано; після збереження більше не показується.",
  "tgSetup.credentialsSubmit": "Зберегти й продовжити",
  "tgSetup.savingCredentials": "Збереження…",
  "tgSetup.phoneLabel": "Номер телефону",
  "tgSetup.phonePlaceholder": "+15551234567",
  "tgSetup.phoneHelp":
    "Разом з кодом країни. Ніде не зберігається - використовується лише для запиту цього одноразового коду підтвердження.",
  "tgSetup.sendCodeSubmit": "Надіслати код",
  "tgSetup.sendingCode": "Надсилання…",
  "tgSetup.useDifferentCredentials": "Використати інші дані",
  "tgSetup.codeLabel": "Код підтвердження",
  "tgSetup.codeHelp": "Telegram прийняв запит для {phone}.",
  "tgSetup.codeHelpApp":
    'Telegram надіслав код повідомленням у застосунку Telegram, у чаті з назвою "Telegram" (це не SMS). Відкрийте його на телефоні чи комп\'ютері.',
  "tgSetup.codeHelpSms": "Telegram надіслав код у SMS на {phone}.",
  "tgSetup.codeHelpCall": "Telegram зателефонує на {phone} і продиктує код.",
  "tgSetup.codeHelpEmail":
    "Telegram вимагає підтвердження через e-mail, якого TeleVault виконати не може, тому цей номер зараз неможливо підключити.",
  "tgSetup.codeSubmit": "Підтвердити",
  "tgSetup.verifying": "Перевірка…",
  "tgSetup.passwordLabel": "Пароль Telegram (2FA)",
  "tgSetup.passwordHelp":
    "Цей акаунт має увімкнену двофакторну автентифікацію - введіть пароль Telegram, щоб завершити підключення.",
  "tgSetup.passwordSubmit": "Завершити підключення",
  "tgSetup.startOver": "Почати спочатку",
  "tgSetup.qrButton": "Увійти за QR-кодом",
  "tgSetup.relinkNote":
    "Ви замінюєте поточне підключення. Воно працює, доки нове не буде підключене, а «Скасувати» залишає його без змін. У будь-якому разі стару сесію НЕ буде завершено автоматично: вона залишиться серед ваших пристроїв Telegram, доки ви її не завершите - на вкладці «Налаштування» в TeleVault (Пристрої Telegram) або в Telegram: Налаштування → Пристрої.",
  "tgSetup.relinkCredentialsNote":
    "Збереження нових API-даних вимкне підключення цього акаунта до TeleVault, доки ви знову не підключите Telegram (архіватор у цей час працювати не зможе). «Скасувати» залишає поточне підключення. Сесія також залишається у списку пристроїв Telegram, а після очищення тут TeleVault більше не зможе її завершити - тому, якщо хочете її прибрати, спершу завершіть її (вкладка «Налаштування» → Пристрої Telegram).",
  "tgSetup.unlinkNotEnded":
    "Telegram відключено тут, але TeleVault не зміг завершити свою сесію всередині Telegram. Видаліть її самостійно в Telegram: Налаштування → Пристрої.",
  "tgSetup.cancelRelink": "Скасувати - залишити поточне підключення",
  "tgSetup.relinkingBar": "Ви перепідключаєте акаунт Telegram.",
  "tgSetup.deviceNote":
    "Зверніть увагу: щоразу, коли ви підключаєте акаунт - навіть той самий на тому самому комп'ютері - Telegram додає новий запис у Налаштування → Пристрої. Попередні автоматично не завершуються; ви можете завершити їх на вкладці «Налаштування» в TeleVault (Пристрої Telegram) або в самому Telegram.",
  "tgSetup.qrPrimaryHint":
    "Найшвидший спосіб: відскануйте QR-код у Telegram на телефоні. Код підтвердження не потрібен.",
  "tgSetup.phoneAlternative":
    "Або скористайтеся номером телефону та кодом підтвердження",
  "tgSetup.qrIntro":
    "Скануйте цей код у Telegram на телефоні. Код входу не потрібен.",
  "tgSetup.qrStep1": "Відкрийте Telegram на телефоні.",
  "tgSetup.qrStep2":
    "Перейдіть у Налаштування → Пристрої → Під’єднати пристрій.",
  "tgSetup.qrStep3":
    "Наведіть камеру на код. Він оновлюється сам приблизно кожні 30 секунд.",
  "tgSetup.qrWarning":
    "Скануйте лише той QR-код, який ви самі створили на цій сторінці. Той, хто відскануює чужий код, віддає доступ до свого акаунта.",
  "tgSetup.qrAlt": "QR-код для входу в Telegram",
  "tgSetup.qrLoading": "Готуємо QR-код…",
  "tgSetup.qrCancel": "Назад",
  "tgSetup.qrExpired": "QR-код застарів або спроба не вдалася. Почніть знову.",
  "tgSetup.linkedBadge": "Підключено",
  "tgSetup.endedBadge": "Сесію завершено",
  "tgSetup.endedBody":
    "Telegram більше не приймає збережену сесію TeleVault: її завершено в Telegram (Налаштування → Пристрої) або самим Telegram. Заархівовані повідомлення не постраждали. Щоб архівувати далі, підключіться знову.",
  "tgSetup.relinkEndedButton": "Підключити знову",
  "tgSetup.linkedBody":
    "Ваш акаунт Telegram підключено для цієї сесії. Повторне підключення замінить збережену сесію на нову. Стару сесію не буде завершено автоматично (див. Налаштування → Пристрої Telegram).",
  "tgSetup.relinkButton": "Підключити інший акаунт",
  "tgSetup.unlinkButton": "Відключити Telegram",
  "tgSetup.unlinking": "Відключення…",
  "tgSetup.unlinkConfirm":
    "Відключити цей акаунт Telegram? Заархівовані повідомлення збережуться - ви можете підключитися знову будь-коли, з тими самими API-даними. TeleVault також завершує свою сесію в Telegram, тож вона зникне з Налаштування → Пристрої.",
  "tgSetup.archiveTitle": "База даних архіву",
  "tgSetup.archiveIntro":
    "Кожен акаунт отримує власну базу даних для зберігання архівованих повідомлень, окрему від усіх інших акаунтів цього застосунку.",
  "tgSetup.archiveStatusChecking": "Перевірка стану архіву…",
  "tgSetup.archiveStatusReady":
    "Архів готовий - збережено повідомлень: {count}.",
  "tgSetup.archiveStatusMissing": "Базу даних архіву ще не створено.",
  "tgSetup.archiveStatusUnavailable":
    "Архів додано, але зараз він недоступний. Спробуйте пізніше або зверніться до адміністратора.",
  "tgSetup.archiveStatusMisconfigured":
    "Архів додано, але базу даних так і не було створено. Це неможливо виправити повторною спробою - негайно зверніться до адміністратора.",
  "tgSetup.provisionButton": "Створити базу даних архіву",
  "tgSetup.provisioning": "Створення…",
  "tgSetup.refreshStatus": "Оновити",
  "tgSetup.allSetBody":
    "Telegram підключено, і ваша база даних архіву готова. Тепер можете перейти до чатів.",
  "tgSetup.continueToChats": "Перейти до чатів",
  "tgSetup.skipForNow": "Пропустити - перейти до чатів",

  "error.invalidInput":
    "Деякі введені значення недійсні. Перевірте довжину та дозволені символи й спробуйте ще раз.",
  "error.invalidApiCredentials":
    "Пара api_id/api_hash недійсна. Перевірте значення на my.telegram.org.",
  "error.telegramCredentialsMissing":
    "Спочатку збережіть свої API-дані Telegram.",
  "error.telegramInvalidPhone": "Цей номер телефону недійсний.",
  "error.telegramFloodWait":
    "Telegram просить зачекати. Спробуйте ще раз за кілька хвилин.",
  "error.telegramNoPendingLink":
    "Термін дії цієї спроби підтвердження минув. Надсилаємо новий код.",
  "error.telegramTooManyAttempts": "Забагато спроб. Надсилаємо новий код.",
  "error.telegramPasswordRequired":
    "Цьому акаунту потрібен пароль Telegram, щоб завершити підключення.",
  "error.telegramCodeRequired": "Потрібен код підтвердження.",
  "error.telegramInvalidPassword": "Пароль неправильний.",
  "error.telegramInvalidCode": "Код неправильний.",
  "error.telegramQrNotScanned": "Спочатку відскануйте QR-код у Telegram.",
  "error.telegramSessionInvalid":
    "Telegram більше не приймає збережену сесію TeleVault (її завершено деінде). Підключіть акаунт Telegram знову.",
  "error.telegramSessionUnreadable":
    "Збережену сесію Telegram неможливо прочитати. Підключіть акаунт Telegram знову.",
  "error.telegramSessionTooNew":
    "Telegram не дозволяє сесії завершувати інші пристрої, доки їй не мине приблизно доба. Спробуйте пізніше.",
  "error.telegramDeviceNotFound": "Цього пристрою вже немає в Telegram.",
  "error.telegramCannotEndCurrent":
    "Це власна сесія TeleVault. Щоб завершити її, скористайтеся «Відключити Telegram».",
  "error.telegramUnreachable":
    "Зараз не вдається зв'язатися з Telegram. Спробуйте трохи пізніше.",
  "error.stopArchiverFirst":
    "Спочатку зупиніть архіватор (і імпорт історії, якщо він запущений) - вони використовують цю сесію Telegram.",
  "error.telegramCodeExpired": "Термін дії коду минув. Надсилаємо новий.",
  "error.archiveOutdated":
    "Базу даних вашого архіву потрібно оновити, перш ніж це можна буде зберегти (блокування чату, правило ігнорування, ім’я відправника). Попросіть того, хто обслуговує цей TeleVault, застосувати оновлення бази (python scripts/migrate_archives.py).",
  "error.databaseNotMigrated":
    "Базу даних ще не налаштовано або не оновлено. Попросіть того, хто обслуговує цей TeleVault, виконати міграції бази даних.",
  "error.blocklistFull":
    "Список заблокованих чатів заповнений. Спершу розблокуйте якийсь чат.",
  "error.ignoreRuleExists":
    "Правило з таким текстом уже є. Щоб змінити, де воно діє, спершу видаліть його.",
  "error.ignoreRulesFull":
    "Список правил ігнорування заповнений. Спершу видаліть якесь правило.",
  "error.chatNotFound": "Цього чату немає у вашому архіві.",
  "error.senderNotFound": "Цього відправника немає у вашому архіві.",
  "error.displayNamesFull":
    "Список власних імен заповнений. Спершу видаліть якесь.",
  "error.archiveAlreadyProvisioned": "У цього акаунта вже є база даних архіву.",
  "error.provisioningPermissionDenied":
    "Роль бази даних, під якою підключається TeleVault, не має прав на створення баз даних. Зверніться до адміністратора.",

  // Admin panel (web/js/views/admin.js)
  "admin.usersCardTitle": "Користувачі",
  "admin.roleAdmin": "Адмін",
  "admin.statusLocked": "Заблоковано",
  "admin.youLabel": "(ви)",
  "admin.adminLabel": "Обліковий запис адміна",
  "admin.lockButton": "Заблокувати",
  "admin.unlockButton": "Розблокувати",
  "admin.deleteButton": "Видалити",
  "admin.tgLinked": "Telegram підключено",
  "admin.tgNotLinked": "Telegram не підключено",
  "admin.tgSessionEnded": "Сесію Telegram завершено",
  "admin.archiveSet": "Архів налаштовано",
  "admin.archiveMissing": "Без архіву",
  "admin.createdLabel": "Створено",
  "admin.lastLoginLabel": "Останній вхід",
  "admin.lockConfirm":
    "Заблокувати цей обліковий запис? Користувач не зможе увійти, доки ви його не розблокуєте.",
  "admin.unlockConfirm": "Розблокувати цей обліковий запис?",
  "admin.invitesCardTitle": "Запрошення",
  "admin.invitesCardBody":
    "Створіть одноразовий токен запрошення для реєстрації. Передайте його напряму - будь-хто, у кого він є, може зареєструватися до завершення терміну дії.",
  "admin.expiresHoursLabel": "Діє протягом (годин)",
  "admin.createInviteButton": "Створити запрошення",
  "admin.creatingInvite": "Створення…",
  "admin.noInvitesYet": "Запрошень ще не створено.",
  "admin.inviteCreatedLabel":
    "Запрошення створено - скопіюйте зараз, повторно воно не відображатиметься:",
  "admin.inviteExpiresLabel": "Діє до",
  "admin.inviteUnused": "Ще не використано",
  "admin.inviteUsedBy": "Використав(ла)",
  "admin.inviteUsedByDeleted": "(обліковий запис видалено)",
  "admin.deleteConfirmTitle": "Видалення облікового запису",
  "admin.deleteConfirmMessage":
    "Це остаточно видалить обліковий запис, його базу даних архіву та підключення Telegram.",
  "admin.searchUsersPlaceholder": "Пошук користувачів за іменем…",
  "admin.searchInvitesPlaceholder": "Пошук запрошень за іменем або #id…",
  "admin.noMatches": "Нічого не знайдено.",
  "admin.inviteStatusUsed": "Використано",
  "admin.inviteStatusExpired": "Прострочено",
  "admin.inviteStatusActive": "Активне",
  "admin.inviteExpiredOnLabel": "Прострочено",
  "admin.inviteDeleteButton": "Видалити",
  "admin.inviteDeleteConfirm":
    "Видалити це запрошення? Його токен одразу перестане працювати. Використані запрошення видалити не можна.",
  // Shared in-app dialogs (web/js/lib/dialog.js)
  "dialog.ok": "OK",
  "dialog.save": "Зберегти",
  "dialog.confirm": "Підтвердити",
  "dialog.typedInputLabel": 'Введіть "{value}" для підтвердження',
  "dialog.typedBlank": "Введіть текст точно так, як показано, щоб продовжити.",
  "dialog.typedMismatch":
    "Не збігається. Перевірте написання та регістр літер.",
  // Сторінка 404 (web/404.html)
  "notFound.title": "Цю сторінку не заархівовано",
  "notFound.body":
    "За цією адресою нічого немає. На відміну від ваших повідомлень, цю сторінку так і не було збережено.",
  "notFound.button": "Повернутися до архіву",
  "admin.copyButton": "Копіювати",
  "admin.copied": "Скопійовано",
  "admin.copyManual": "Виділено - натисніть Ctrl+C",
  "auth.invalidInput":
    "Деякі введені значення неприпустимі. Перевірте їх і спробуйте ще раз.",
  // Футер / юридичні сторінки
  "app.releaseStage": "Закрите бета-тестування",
  "legal.tosLink": "Умови користування",
  "legal.privacyLink": "Політика конфіденційності",
  "legal.backHome": "← Назад до TeleVault",
  "legal.pageNote":
    "Цей документ наведено англійською мовою. Якщо колись з'явиться переклад, переважну силу матиме англомовна версія.",
  // Прапорець згоди при реєстрації - текст посилань стоїть у реченні, тому потрібна окрема граматична форма
  "register.termsPrefix": "Я погоджуюся з ",
  "register.termsTosLink": "Умовами користування",
  "register.termsMiddle": " та підтверджую ознайомлення з ",
  "register.termsPrivacyLink": "Політикою конфіденційності",
  // Помилки входу / реєстрації (коди причин з api/routes/auth.py)
  "error.invalidCredentials": "Неправильне ім'я користувача або пароль.",
  "error.loginRateLimitedIp":
    "Забагато невдалих спроб входу з цієї адреси. Спробуйте пізніше.",
  "error.loginRateLimitedAccount":
    "Забагато невдалих спроб входу для цього облікового запису. Спробуйте пізніше.",
  "error.accountLocked":
    "Цей обліковий запис заблоковано. Зверніться до адміністратора.",
  "error.adminExists":
    "Обліковий запис адміністратора вже існує. Попросіть запрошення в адміністратора.",
  "error.usernameTaken": "Це ім'я користувача вже зайняте.",
  "error.inviteInvalid":
    "Цей токен запрошення недійсний, прострочений або вже використаний.",
  "error.termsNotAccepted":
    "Щоб створити обліковий запис, потрібно погодитися з Умовами користування та підтвердити ознайомлення з Політикою конфіденційності.",

  // Chat view (web/js/views/chat-view.js) - Ukrainian needs all four plural forms (one/few/many/other)
  "cv.panelLabel": "Панель чатів",
  "cv.switchLabel": "Що показувати",
  "cv.modeChats": "Чати",
  "cv.modeMessages": "Повідомлення",
  "cv.modeDeleted": "Видалені",
  "cv.searchLabel": "Пошук",
  "cv.searchChats": "Пошук чатів…",
  "cv.conversationLabel": "Розмова",
  "cv.noChatMatch": "Жоден чат не відповідає пошуку.",
  "cv.loadMore": "Показати ще",
  "cv.deletedShort": "Видалено",
  "cv.editedCount": "змінено: {n}",
  "cv.deletedCount": "видалено: {n}",
  "cv.unreadCount": "Непрочитані: {n}",
  "cv.messagesCount.one": "{n} повідомлення",
  "cv.messagesCount.few": "{n} повідомлення",
  "cv.messagesCount.many": "{n} повідомлень",
  "cv.messagesCount.other": "{n} повідомлення",
  "cv.editedTimes.one": "Змінено {n} раз",
  "cv.editedTimes.few": "Змінено {n} рази",
  "cv.editedTimes.many": "Змінено {n} разів",
  "cv.editedTimes.other": "Змінено {n} раза",
  "cv.editedUnknown": "Змінено",
  "cv.deletedPreserved": "Видалено {time}",
  "cv.versionOriginal": "Оригінал",
  "cv.textWithheld": "Текст не збережено (вимкнено в налаштуваннях)",
  "cv.noHistory": "Попередніх версій не збережено.",
  "cv.selectChat": "Оберіть чат, щоб переглянути його архів.",
  "cv.back": "Назад до чатів",
  "cv.jumpLatest": "До останніх повідомлень",
  "cv.readOnly": "Перегляд архіву - лише читання",
  "cv.unreadBar": "Непрочитані повідомлення",
  "cv.receiptRead": "Прочитано",
  "cv.receiptSent":
    "Надіслано. Ще не прочитано - або людина приховала підтвердження прочитання.",
  "cv.unreadDismiss": "Закрити",
  "cv.unreadDismissHint":
    "Вважати все показане тут прочитаним у TeleVault. У Telegram нічого не позначається прочитаним, тож ніхто не бачить підтвердження прочитання.",
  "cv.blockedBadge": "Не архівується",
  "cv.block": "Заблокувати чат",
  "cv.blockTitle": "Заблокувати «{name}»?",
  "cv.blockMessage":
    "Відтепер нічого нового з цього чату не зберігається. Уже заархівовані повідомлення залишаються.\n\nУсе, що надійде, поки чат заблоковано, не зберігається ніколи, і розблокування пізніше цього не поверне.\n\nСкасувати можна в Налаштуваннях → Чати без архівування.",
  "cv.blockConfirm": "Припинити архівування чату",
  "cv.unblock": "Знову архівувати чат",
  "cv.unblockTitle": "Знову архівувати «{name}»?",
  "cv.unblockMessage":
    "Нові повідомлення з цього чату знову зберігатимуться, починаючи з наступного.\n\nУсе, що надійшло, поки чат був заблокований, не зберігалося, тож цих повідомлень не буде. Раніше заархівовані повідомлення не змінюються.",
  "cv.unblockConfirm": "Знову архівувати",
  "cv.you": "Ви",
  "cv.purge": "Видалити збережене",
  "cv.purgeTitle": "Видалити все, що збережено для «{name}»?",
  "cv.purgeMessage":
    "Це назавжди видалить усе, що TeleVault зберіг для цього чату: повідомлення, історію змін, збережені копії видалених повідомлень та історію backfill. Скасувати це неможливо.\n\nВаш обліковий запис Telegram не змінюється. Якщо чат не заблоковано і він знову напише вам, архівування почнеться знову з того повідомлення.",
  "cv.purgeConfirm": "Видалити назавжди",
  "cv.purgeAlsoUnblock":
    "Також припинити блокування цього чату (архівувати його знову, якщо він напише мені)",
  "cv.purgeDone": "Видалено. Повідомлень: {messages}. Змін: {edits}.",
  "cv.purgeRuleKept":
    "Чат досі в списку «Чати без архівування», тому нові повідомлення з нього не зберігаються.",
  "error.messageNotFound": "Цього повідомлення немає в цьому чаті.",

  // Chat view, step D - narrowing, search, date jump, panel overlay and resizer
  "cv.panelToggle": "Показати список чатів",
  "cv.resizeLabel": "Змінити ширину панелі чатів",
  "cv.filterLabel": "Які повідомлення показувати",
  "cv.kind.all": "Усі",
  "cv.kind.edited": "Змінені",
  "cv.kind.deleted": "Видалені",
  "cv.chatSearchPlaceholder": "Пошук у цьому чаті…",
  "cv.chatSearchLabel": "Пошук у цьому чаті",
  "cv.dateLabel": "Перейти до дати",
  "cv.filterQuery": "Показано повідомлення, що містять «{q}».",
  "cv.filterEdited": "Показано лише змінені повідомлення.",
  "cv.filterEditedQuery":
    "Показано лише змінені повідомлення, що містять «{q}».",
  "cv.filterDeleted": "Показано лише видалені повідомлення.",
  "cv.filterDeletedQuery":
    "Показано лише видалені повідомлення, що містять «{q}».",
  "cv.files.label": "Тип файлу",
  "cv.files.photo": "Фото",
  "cv.files.video": "Відео",
  "cv.files.voice": "Голосові повідомлення",
  "cv.files.audio": "Аудіо",
  "cv.files.document": "Файли",
  "cv.filterFile": "Показано лише повідомлення з файлами типу: {types}.",
  "cv.filterFileAlso": "Тип файлу: {types}.",
  "cv.clearFilter": "Показати всі повідомлення",
  "cv.showInContext": "Показати в контексті",
  "cv.noMatch": "Жодне повідомлення не підійшло.",
  "cv.emptyChat": "Для цього чату ще нічого не збережено.",

  // Власні імена та історія імен (Phase 3)
  "sender.open":
    "Перейменувати відправника або переглянути його попередні імена",
  "sender.title": "Відправник: {name}",
  "sender.message":
    "Дайте цій людині власне ім’я. Воно показується лише тут, у TeleVault: у Telegram нічого не надсилається, а збережені повідомлення не змінюються.",
  "sender.fieldLabel": "Ваше ім’я для неї",
  "sender.save": "Зберегти",
  "sender.renameChat": "Дати цій людині власне ім’я",
  "sender.historyOpen": "Імена, під якими бачили цю людину",
  "sender.historyDialogTitle": "Імена: {name}",
  "sender.historyMessage":
    "Усі імена, під якими TeleVault бачив цю людину, від найновішого.",
  "sender.remove": "Прибрати моє ім’я",
  "sender.blank": "Введіть ім’я або скористайтеся «Прибрати моє ім’я».",
  "sender.blankNew": "Спершу введіть ім’я.",
  "sender.historyTitle": "Імена, під якими TeleVault бачив людину",
  "sender.firstSeen": "вперше побачено {date}",
  "sender.seenOn": "побачено {date}",
  "sender.noName": "(без імені)",
  "sender.noChanges":
    "Змін імені поки не помічено. Зміну видно, коли людина пише наступного разу, тож дата — це коли TeleVault її побачив, а не коли людина змінила ім’я.",
  // Мітки дзвінків (js/lib/call-labels.js): в архіві вони зберігаються англійською; тут їхній вигляд в інтерфейсі.
  "call.voice": "Голосовий дзвінок",
  "call.video": "Відеодзвінок",
  "call.generic": "Дзвінок",
  "call.missed": "[Пропущений дзвінок]",
  "call.declined": "[Відхилений дзвінок]",
  "call.endedDisconnected": "[Дзвінок завершено (розрив зʼєднання)]",
  "call.unknown": "невідомий результат",
  "call.disconnected": "розрив зʼєднання",
  "call.sec": "{n} с",
  "call.minSec": "{m} хв {s} с",
};
