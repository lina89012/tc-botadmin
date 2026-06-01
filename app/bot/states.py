"""
Imena sostoyaniy FSM (konechnyy avtomat dialogov bota).
"""

# Startovye
START = "start"
WAIT_CONTRACT = "wait_contract"
MAIN_MENU = "main_menu"

# Vybor kategorii
CATEGORY_CHOOSE = "category_choose"

# Stsenariy vvoz/vyvoz
IMPEX_WAIT_DIR = "impex_wait_dir"
IMPEX_WAIT_CAR = "impex_wait_car"
IMPEX_WAIT_DATE = "impex_wait_date"
IMPEX_WAIT_GATE = "impex_wait_gate"
IMPEX_WAIT_DURATION = "impex_wait_duration"
IMPEX_WAIT_RESP = "impex_wait_resp"
IMPEX_WAIT_RESP_PHONE = "impex_wait_resp_phone"
IMPEX_WAIT_CARGO = "impex_wait_cargo"
IMPEX_WAIT_PRIORITY = "impex_wait_priority"

# Stsenariy tekhnicheskikh rabot (ML-marshrutizatsiya)
WORK_WAIT_TYPE = "work_wait_type"
WORK_WAIT_DESC = "work_wait_desc"
WORK_WAIT_DATE = "work_wait_date"
WORK_WAIT_PHOTO = "work_wait_photo"
# WORK_WAIT_PRIORITY ostavlen dlya sovmestimosti s aktivnymi sessiyami
WORK_WAIT_PRIORITY = "work_wait_priority"

# Stsenariy naryad-dopuska
PERMIT_WAIT_DESC = "permit_wait_desc"
PERMIT_WAIT_PHOTO = "permit_wait_photo"
PERMIT_WAIT_TIME = "permit_wait_time"
PERMIT_WAIT_MARKETING = "permit_wait_marketing"
PERMIT_WAIT_IMPEX_OFFER = "permit_wait_impex_offer"

# Ustarevshie psevdonimy (sokhraneny dlya sovmestimosti s aktivnymi sessiyami)
REPAIR_WAIT_DESC = "repair_wait_desc"
REPAIR_WAIT_DATE = "repair_wait_date"
REPAIR_WAIT_NIGHT = "repair_wait_night"
REPAIR_WAIT_HOTPERMIT = "repair_wait_hotpermit"
RM_WAIT_DESC = "rm_wait_desc"
RM_WAIT_PHOTO = "rm_wait_photo"
RM_WAIT_PRIORITY = "rm_wait_priority"

# Stsenariy propuska
PASS_WAIT_EMPLOYEE_NAME = "pass_wait_employee_name"
PASS_WAIT_EMPLOYEE_PHONE = "pass_wait_employee_phone"
PASS_WAIT_CONFIRM = "pass_wait_confirm"

# Svyaz s adminom
ADMIN_WAIT_MESSAGE = "admin_wait_message"

# Smena aktivnogo dogovora (/switch)
SWITCH_WAIT_CONTRACT = "switch_wait_contract"

# Dobavlenie novogo dogovora (/add_contract)
ADD_CONTRACT = "add_contract"

# Podtverzhdenie vykhoda iz dogovora
LOGOUT_CONFIRM = "logout_confirm"

# Otsenka kachestva
RATING_WAIT_STARS = "rating_wait_stars"
RATING_WAIT_COMMENT = "rating_wait_comment"
