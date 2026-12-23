"""Small, server-scored entry checks. The model never gets the new point or answer key."""
import base64
import io
import secrets

from PIL import Image, ImageDraw, ImageFont

from .learning_skills import variant_key


def chart(r, x):
    """Render a normalized impedance chart. Only the image crosses the API."""
    image = Image.new("RGB", (580, 496), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.ellipse((93, 51, 487, 445), outline="#547071", width=2)
    draw.line((93, 248, 487, 248), fill="#a9bbb6", width=2)
    font = ImageFont.load_default(size=24)

    def xy(a, b, scale=197):
        z = complex(a, b)
        g = (z - 1) / (z + 1)
        return round(290 + scale * g.real), round(248 - scale * g.imag)

    for value in sorted({r, r+1.3, .15 if r >= .65 else 4.5}):
        draw.line([xy(value, j/8) for j in range(-800, 801)], fill="#468680", width=2)
        u, v = xy(value, 0)
        draw.text((u, v+14), f"{value:g}", font=font, anchor="mm", fill="#1e5049",
                  stroke_width=2, stroke_fill="white")
    for value in sorted({abs(x), abs(x)+1.2, .2 if abs(x) > .6 else 4.5}):
        for sign in (-1, 1):
            b = sign * value
            draw.line([xy(j/32, b) for j in range(1601)], fill="#9ea5c6", width=2)
            draw.text(xy(0, b, 223), f"{b:+g}", font=font, anchor="mm", fill="#485092",
                      stroke_width=2, stroke_fill="white")
    u, v = xy(r, x)
    draw.ellipse((u-8, v-8, u+8, v+8), fill="#b6361b", outline="white", width=2)
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def options(prompt, correct, distractors, feedback, **metadata):
    choices = [correct, *distractors]
    if len(set(choices)) != 4:
        raise ValueError("ambiguous probe")
    secrets.SystemRandom().shuffle(choices)
    return dict(prompt=prompt, options=choices, correct=choices.index(correct), feedback=feedback, **metadata)


def generate(skill, rng=None):
    rng = rng or secrets.SystemRandom()
    n, m = rng.randint(3, 33), rng.randint(2, 8)
    if skill == "impedance.read":
        r = rng.choice([.4, .45, .5, .55, .7, .8, .9, 1., 1.1])
        x = rng.choice([-.95, -.8, -.7, -.5, -.4, .4, .5, .7, .8, .95])
        # Label both the correct and distractor contours. Do not mark the axes with the answer.
        z = lambda a, b: f"{a:g} {'+' if b > 0 else '−'} j{abs(b):g}"
        return options("阻抗圆图中，红点的归一化阻抗是多少？轴上为电阻圆刻度，外侧为电抗弧刻度。",
            z(r,x), [z(r,-x), z(r+1.3,x), z(r+1.3,-x)],
            "沿闭合电阻圆找到横轴刻度，再沿电抗弧看外侧的正负号。只核对交点，不做匹配设计。",
            point=[r,x])
    if skill == "impedance.cancel":
        x = n * rng.choice([-1, 1])
        return options(f"负载为 {n+25} {'+' if x > 0 else '−'} j{n} Ω，串联 jXs 消掉虚部。Xs 取多少 Ω？",
            str(-x), [str(x), str(n+25), "0"], "串联时电抗相加。只要令原电抗与新增电抗之和为零。")
    if skill == "impedance.match":
        z = rng.choice([50, 60, 75])
        r, x = rng.choice([z, z+n]), rng.choice([0, n, -n])
        cases = ["匹配", "不匹配，仅实部不同", "不匹配，仅虚部不同", "不匹配，两部分均不同"]
        correct = cases.pop(int(r != z) + 2 * int(x != 0))
        return options(f"同一参考面上 Z₀ = {z} Ω，补偿后阻抗为 {r} {'+' if x >= 0 else '−'} j{abs(x)} Ω。如何判断匹配？",
            correct, cases, "分别比较实部和虚部。参考阻抗为实数时，两项都相同才匹配。")
    if skill == "echo.distance":
        return options(f"单一反射点，时间零点已校准。往返时差 {n/10:g} μs，速度 2×10⁸ m/s。反射点有多远（m）？",
            str(n*10), [str(n*20), str(n*5), str(n*100)], "发射到回波经过一来一回。把时间换成秒，乘波速后取一半。")
    if skill == "rc.tau":
        return options(f"一阶 RC 电路的等效电阻 {m} kΩ、电容 {n} nF，时间常数是多少 μs？",
            str(n*m), [str(n*m*1000), str(n*m/1000), str(n)], "先换单位。一千欧乘一纳法等于一微秒。")
    if skill == "scale.length":
        return options(f"显微镜标尺每格 {m} μm，样本占 {n} 格。样本长度是多少 μm？",
            str(n*m), [str(n), str(n+m), str(n*m*10)], "在同一倍率下，格数乘每格对应的长度。")
    if skill == "circuit.current":
        return options(f"定值电阻为 {n} Ω，两端直流电压为 {m*n} V。电流多大（A）？",
            str(m), [str(n*m), str(n*n*m), str(m/10)], "用同一电阻两端的电压除以它的阻值。")
    if skill == "circuit.power":
        return options(f"直流元件两端电压 {n} V，通过的电流 {m} A。求功率大小（W）。",
            str(n*m), [str(n), str(n+m), str(n*m*10)], "直流条件下，将同一个元件的电压与电流大小相乘。")
    raise ValueError("unsupported diagnostic")


def next_item(operation, seen):
    for _ in range(60):
        item = generate(operation["skill_id"])
        variant = variant_key(operation["skill_id"], operation["family"], item["prompt"], point=item.get("point"))
        if variant not in seen:
            return dict(item, variant=variant)
    return None  # Exhausted new conditions. Never certify a repeated answer.


def public(item):
    result = dict(prompt=item["prompt"], options=item["options"])
    if "point" in item:
        result["image"] = chart(*item["point"])
    return result
