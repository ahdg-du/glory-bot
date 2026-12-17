import json, traceback
import guest_generator as gg

try:
    acc = gg.AccountGenerator.create_one(region="BD", prefix="ALAMIN", active_mode=False)
    print("RESULT:", json.dumps(acc, indent=2, default=str)[:3000] if acc else "None")
except Exception:
    traceback.print_exc()
