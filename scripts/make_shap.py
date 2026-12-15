import json
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import shap

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app, db, forecast_service  # noqa: E402
from core.explain import explain_row  # noqa: E402
from core.features import make_row  # noqa: E402

USER_ID = 1
BASE_DATE = date(2016, 8, 31)


def main():
    app = create_app()
    with app.app_context():
        history = db.get_recent_history(USER_ID, BASE_DATE, 60)
        bundle = forecast_service.get_bundle()
        values = [item["kwh"] for item in history]
        target_date = BASE_DATE + timedelta(days=1)
        row = make_row(USER_ID, values, target_date)
        frame = pd.DataFrame([row], columns=bundle["features"])

        explainer = shap.TreeExplainer(bundle["booster"])
        explanation = explainer(frame)
        raw_values = explanation.values[0]
        feature_names = list(bundle["features"])
        user_index = feature_names.index("user_id")
        base_adjusted = float(explanation.base_values[0]) + float(raw_values[user_index])
        allowed_values = np.delete(raw_values, user_index)
        allowed_names = [name for name in feature_names if name != "user_id"]
        allowed_data = np.delete(frame.iloc[0].to_numpy(dtype=float), user_index)

        adjusted = shap.Explanation(
            values=allowed_values,
            base_values=base_adjusted,
            data=allowed_data,
            feature_names=allowed_names,
        )
        shap.plots.waterfall(adjusted, max_display=12, show=False)
        plt.title(f"SHAP waterfall: user_id={USER_ID}, target={target_date}")
        figures = ROOT / "docs" / "figures"
        figures.mkdir(parents=True, exist_ok=True)
        png = figures / "shap_user1_2016-08-31.png"
        plt.savefig(png, dpi=170, bbox_inches="tight")
        plt.close()

        static_dir = ROOT / "app" / "static" / "figures"
        static_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(png, static_dir / png.name)

        result = explain_row(bundle, USER_ID, values, BASE_DATE)
        output = figures / "shap_user1_2016-08-31.json"
        output.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print("saved:", png)
        print("saved:", output)
        print(
            "prediction_kwh:",
            result["prediction_kwh"],
            "base_value:",
            result["base_value"],
        )


if __name__ == "__main__":
    main()
