"""Browser regression test. Requires Playwright and its Chromium browser."""

import pytest
from fastapi.testclient import TestClient

from app.main import app


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
def test_showcase_mouse_controls(motion: str) -> None:
    playwright = pytest.importorskip("playwright.sync_api")
    client = TestClient(app)

    def serve_page(route: playwright.Route) -> None:
        url = route.request.url
        if url.startswith("http://testserver/api/"):
            route.fulfill(json={"history": [], "csrf_token": "test"})
        elif url.startswith("http://testserver/"):
            response = client.get(url)
            route.fulfill(body=response.content, content_type=response.headers["content-type"])
        else:
            route.abort()

    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(reduced_motion=motion)
        page.set_default_timeout(5000)
        page.clock.install()
        page.route("**/*", serve_page)
        page.goto("http://testserver/")
        home_shadow = page.locator(".hero .showcase-slide").first.evaluate(
            "el => getComputedStyle(el).boxShadow"
        )
        assert home_shadow != "none"
        action = page.locator(".hero-actions .button")
        assert action.get_attribute("href") == "#consultation"
        assert action.evaluate("el => getComputedStyle(el).backgroundColor") == "rgb(232, 234, 250)"
        assert action.evaluate("el => getComputedStyle(el).borderRadius") == "12px"
        for selector, radius in (
            (".language-toggle", 8), (".chat-widget", 16), (".message-bot", 12),
            (".chat-form", 12), (".send-icon", 8), (".intro-strip", 0), (".site-footer", 0),
        ):
            assert page.locator(selector).first.evaluate(
                "el => getComputedStyle(el).borderRadius"
            ) == f"{radius}px"
        front = page.locator('.hero [data-position="front"]')
        side = page.locator('.hero [data-position="right"]')
        assert front.evaluate("el => getComputedStyle(el).borderRadius") == "12px"
        assert side.evaluate("el => getComputedStyle(el).filter") == "brightness(1)"
        assert float(side.evaluate("el => getComputedStyle(el).opacity")) == pytest.approx(.62)
        start = [card.bounding_box()["x"] for card in (front, side)]
        page.mouse.move(60, 200)
        page.clock.run_for(850)
        shifts = [x - card.bounding_box()["x"] for x, card in zip(start, (front, side))]
        if motion == "reduce":
            assert shifts == [0, 0]
        else:
            assert 0 < shifts[1] < shifts[0] <= 8
        page.evaluate("window.scrollTo({top: 220, behavior: 'instant'})")
        strip = page.locator(".intro-strip")
        point = strip.bounding_box()
        page.mouse.move(1180, point["y"] + 35)
        page.clock.run_for(80)
        halfway = front.bounding_box()["x"]
        page.clock.run_for(800)
        if motion == "no-preference":
            assert start[0] - shifts[0] < halfway < front.bounding_box()["x"]
            assert front.bounding_box()["x"] > start[0]
            assert strip.locator(".water-saturation").evaluate("""canvas =>
                canvas.getContext("2d").getImageData(0,0,canvas.width,canvas.height)
                    .data.some((v,i) => i % 4 === 3 && v > 0)""")
        else:
            assert front.bounding_box()["x"] == start[0]
        page.evaluate("window.scrollTo({top: 0, behavior: 'instant'})")
        page.mouse.move(640, 360)
        page.clock.run_for(850)
        assert front.bounding_box()["x"] == pytest.approx(start[0])
        for selector in (".intro-strip", ".demo-section"):
            current = page.locator(f"{selector} .water-current")
            animation, duration = current.evaluate(
                """el => {
                    const css = getComputedStyle(el, '::before');
                    return [css.animationName, css.animationDuration];
                }"""
            )
            assert animation == ("none" if motion == "reduce" else "palette-flow")
            swell = current.locator(".water-swell")
            assert swell.is_visible() == (motion == "no-preference")
            if motion == "no-preference":
                assert duration == "9s"
                assert swell.evaluate("el => getComputedStyle(el).mixBlendMode") == "luminosity"
                assert current.evaluate("el => getComputedStyle(el).pointerEvents") == "none"
            tint = page.locator(f"{selector} .water-saturation")
            assert tint.is_visible() == (motion == "no-preference")
            assert tint.evaluate("el => getComputedStyle(el).pointerEvents") == "none"
        if motion == "no-preference":
            swell = page.locator(".intro-strip .water-swell")
            swell.evaluate("el => el.scrollIntoView({block: 'center', behavior: 'instant'})")
            local_wave = """canvas => canvas.getContext("2d").getImageData(24, 20, 6, 6)
                .data.some((v, i) => i % 4 === 3 && v > 0)"""
            page.wait_for_function("() => (" + local_wave + ")(document.querySelector('.intro-strip .water-swell'))")
            # Compare both impulses at the same age, independent of browser load.
            page.clock.pause_at(page.evaluate("Date.now() / 1000 + 1"))
            page.clock.run_for(80)
            tint = page.locator(".intro-strip .water-saturation")
            tint.evaluate("""canvas => {
                const rect = canvas.getBoundingClientRect();
                canvas.parentElement.dispatchEvent(new PointerEvent("pointermove", {
                    pointerType: "mouse", clientX: rect.left + 80, clientY: rect.top + 70
                }));
            }""")
            has_ripples = """canvas => canvas.getContext("2d")
                .getImageData(0, 0, canvas.width, canvas.height).data.some((value, i) => i % 4 === 3 && value > 0)"""
            page.clock.run_for(48)
            assert tint.evaluate(has_ripples)
            wave_area = """canvas => canvas.getContext("2d")
                .getImageData(0, 0, canvas.width, canvas.height).data
                .reduce((total, value, i) => total + (i % 4 === 3 && value > 5), 0)"""
            trail_area = tint.evaluate(wave_area)
            assert tint.evaluate("el => getComputedStyle(el).mixBlendMode") == "saturation"
            peak_tint = """canvas => canvas.getContext("2d")
                .getImageData(0, 0, canvas.width, canvas.height).data
                .reduce((peak, value, i) => i % 4 === 3 ? Math.max(peak, value) : peak, 0)"""
            assert 72 < tint.evaluate(peak_tint) <= 144
            page.clock.run_for(48)
            assert swell.evaluate(local_wave)
            assert swell.evaluate(has_ripples)
            page.clock.run_for(1452)
            assert tint.evaluate(has_ripples)
            page.clock.fast_forward(1000)
            assert not tint.evaluate(has_ripples)
            page.clock.run_for(80)
            assert swell.evaluate(local_wave)
            click = """canvas => {
                const rect = canvas.getBoundingClientRect();
                canvas.parentElement.dispatchEvent(new MouseEvent("click", {
                    clientX: rect.left + 80, clientY: rect.top + 70
                }));
            }"""
            tint.evaluate(click)
            page.clock.run_for(48)
            assert tint.evaluate(wave_area) > trail_area * 2
            assert tint.evaluate(peak_tint) == 255
            page.locator(".chat-widget").dispatch_event("click")
            page.clock.run_for(48)
            assert not page.locator(".demo-section .water-saturation").evaluate(has_ripples)
            assert swell.evaluate(local_wave)
            assert swell.evaluate(has_ripples)
            page.clock.fast_forward(2500)
            page.clock.run_for(80)
            assert swell.evaluate(local_wave)
            # An identical drop at a different phase must propagate differently.
            # The tint canvas contains only the impulse, without background lighting.
            def sample_drop() -> list[int]:
                tint.evaluate(click)
                page.clock.run_for(320)
                return tint.evaluate("""canvas => Array.from(canvas.getContext("2d")
                    .getImageData(6, 3, 42, 42).data.filter((v, i) => i % 4 === 3))""")

            first = sample_drop()
            page.clock.fast_forward(2720)
            second = sample_drop()
            assert sum(abs(a - b) for a, b in zip(first, second)) > 1000
            page.clock.resume()
            page.locator(".demo-section").scroll_into_view_if_needed()
            playwright.expect(swell).to_have_attribute("width", "1")
            swell.scroll_into_view_if_needed()
            playwright.expect(swell).not_to_have_attribute("width", "1")
            page.mouse.move(0, 0)
            check_rotation_frames(page)
            page.goto("http://testserver/")
        box = page.locator(".showcase-stage").bounding_box()
        assert box
        x = box["x"] + box["width"] / 2
        y = box["y"] + box["height"] / 2

        def check_front(slug: str) -> None:
            playwright.expect(page.locator('[data-position="front"]')).to_have_attribute(
                "href", f"/solutions#{slug}"
            )
            assert page.url == "http://testserver/"
            page.locator(".showcase-stage").evaluate(
                "stage => Promise.all(stage.getAnimations({subtree: true}).map(a => a.finished))"
            )

        check_front("bereg")
        page.mouse.click(x + box["width"] * 0.41, y)
        check_front("ridge")
        page.mouse.move(0, 0)
        page.clock.fast_forward(6000)
        check_front("ridge")
        page.mouse.click(x - box["width"] * 0.41, y)
        check_front("bereg")
        page.mouse.move(x, y)
        page.mouse.wheel(0, -100)
        check_front("route")
        assert page.evaluate("window.scrollY") == 0
        page.wait_for_timeout(400)  # Separate wheel gestures.
        page.mouse.wheel(0, 100)
        check_front("bereg")
        for offset, slug in [(-110, "ridge"), (110, "bereg"), (15, "bereg")]:
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + offset, y, steps=6)
            page.mouse.up()
            check_front(slug)

        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(10, y, steps=6)
        page.mouse.up()
        check_front("ridge")
        page.mouse.click(x, y)
        page.wait_for_url("**/solutions#ridge", timeout=3000)
        ridge = page.locator('#ridge [data-position="front"]')
        portfolio_shadow = page.locator('#ridge [data-position="left"]').evaluate(
            "el => getComputedStyle(el).boxShadow"
        )
        assert portfolio_shadow == home_shadow
        for slug in ("bereg", "ridge", "route", "nexus"):
            cards = page.locator(f"#{slug} .showcase-slide")
            assert cards.evaluate_all("""cards => cards.every(card => {
                const style = getComputedStyle(card);
                const position = card.dataset.position;
                const opacity = position.startsWith('far-') ? .38 : 1;
                const side = position === 'left' || position === 'right';
                const filter = side ? 'brightness(1) contrast(0.47) brightness(1.36)' : 'brightness(1)';
                return style.borderRadius === '12px' && style.filter === filter
                    && Number(style.opacity) === opacity;
            })""")
        ridge.click()
        page.locator("dialog[open]").press("ArrowLeft")
        playwright.expect(ridge).to_have_attribute("data-image", "ridge-5")
        assert page.locator("dialog[open] img").get_attribute("src").endswith("ridge-5-en.webp")
        page.keyboard.press("Escape")
        page.locator("#language-toggle").click()
        playwright.expect(ridge).to_have_attribute("data-image", "ridge-5")
        for n in range(1, 6):
            card = page.locator(f'[data-image="ridge-{n}"]')
            assert card.get_attribute("href").endswith(f"ridge-{n}-ru.webp")
            assert card.locator("img").get_attribute("src") == card.get_attribute("href")
        page.locator("#language-toggle").click()
        page.locator("#bereg .showcase-stage").scroll_into_view_if_needed()
        front = page.locator('#bereg [data-position="front"]')
        for n in (1, 2, 3, 4, 5, 1):
            playwright.expect(front).to_have_attribute("data-image", f"bereg-{n}")
            assert page.locator("#bereg .showcase-slide:visible").count() == 5
            front.hover()
            page.mouse.wheel(0, 100)
            page.wait_for_timeout(400)
            page.locator("#bereg .showcase-stage").evaluate(
                "stage => Promise.all(stage.getAnimations({subtree: true}).map(a => a.finished))"
            )
        playwright.expect(ridge).to_have_attribute("data-image", "ridge-5")
        page.locator("#language-toggle").click()
        playwright.expect(front).to_have_attribute("data-image", "bereg-2")
        for n in range(1, 6):
            link = page.locator(f'[data-image="bereg-{n}"]')
            assert link.get_attribute("href").endswith(f"bereg-{n}-ru.webp")
            assert link.locator("img").get_attribute("src") == link.get_attribute("href")
        front.click()
        assert page.locator("dialog[open] img").get_attribute("src").endswith("bereg-2-ru.webp")
        viewer = page.locator("dialog[open]")
        assert viewer.locator("p, button").count() == 0
        viewer.hover()
        page.mouse.wheel(0, 120)
        playwright.expect(front).to_have_attribute("data-image", "bereg-3")
        assert viewer.locator("img").get_attribute("src") == front.get_attribute("href")

        bounds = viewer.bounding_box()
        assert bounds
        cx = bounds["x"] + bounds["width"] / 2
        cy = bounds["y"] + bounds["height"] / 2
        page.mouse.move(cx, cy)
        page.mouse.down()
        page.mouse.move(cx - 180, cy, steps=8)
        if motion == "no-preference":
            assert viewer.locator("img").count() == 2
            assert viewer.evaluate("d => d.getAnimations({subtree:true}).length") == 1
            gap = viewer.evaluate("""d => {
                const [a,b] = [...d.querySelectorAll("img")].map(i => i.getBoundingClientRect());
                return Math.abs(a.right - b.left);
            }""")
            assert gap < 1
        page.mouse.up()
        playwright.expect(front).to_have_attribute("data-image", "bereg-4")
        assert viewer.locator("img").get_attribute("src") == front.get_attribute("href")
        viewer.click()
        playwright.expect(viewer).to_have_count(0)
        playwright.expect(front).to_have_attribute("data-image", "bereg-4")

        front.click()
        viewer.hover()
        page.mouse.wheel(0, -120)
        playwright.expect(front).to_have_attribute("data-image", "bereg-3")
        page.keyboard.press("Escape")
        playwright.expect(viewer).to_have_count(0)

        assert page.locator("#services article").evaluate_all(
            "cards => cards.map(card => card.id)"
        ) == ["bereg", "ridge", "route", "nexus"]
        for slug in ("route", "nexus"):
            active = page.locator(f'#{slug} [data-position="front"]')
            active.click()
            viewer.press("ArrowRight")
            playwright.expect(active).to_have_attribute("data-image", f"{slug}-2")
            assert viewer.locator("img").get_attribute("src").endswith(f"{slug}-2-ru.webp")
            page.keyboard.press("Escape")
            playwright.expect(viewer).to_have_count(0)
        page.locator("#language-toggle").click()
        for slug in ("route", "nexus"):
            active = page.locator(f'#{slug} [data-position="front"]')
            assert active.get_attribute("data-image") == f"{slug}-2"
            assert active.locator("img").get_attribute("src").endswith(f"{slug}-2-en.webp")
            assert active.locator("img").get_attribute("src") == active.get_attribute("href")
        browser.close()


def check_rotation_frames(page) -> None:
    # Compare by role so that DOM order cannot mask a different wraparound path.
    sample = """async (stage, direction) => {
        const side = direction === 1 ? "right" : "left";
        const cards = [...stage.querySelectorAll(".showcase-slide")];
        const at = name => cards.find(card => card.dataset.position === name);
        const cycle = [];
        for (let step = 0; step < cards.length; step++) {
            const ordered = [at("front"), at(side), ...cards.filter(
                card => card !== at("front") && card !== at(side)
            ).sort((a,b) => a.dataset.position.localeCompare(b.dataset.position))];
            ordered[1].click();
            // A hover transition may also be running when the carousel is clicked.
            const animations = ordered.map(card => card.getAnimations().find(
                animation => animation.effect.getKeyframes().some(frame => frame.transform)
            ));
            const paths = animations.slice(0, 2).map(a => [
                a.effect.getTiming().duration, a.effect.getTiming().easing, a.effect.getKeyframes()
            ]);
            animations.forEach(a => a.pause());
            const frames = [0, .125, .25, .375, .49, .5, .51, .625, .75, .875, 1].map(t => {
                animations.forEach(a => a.currentTime = t * a.effect.getTiming().duration);
                if (t === .5) {
                    const [left, right] = ordered.slice(0, 2).map(c => c.getBoundingClientRect())
                        .sort((a,b) => a.x - b.x);
                    if (left.right > right.left) throw Error("Overlapping at layer swap");
                }
                return ordered.map(card => {
                    const s = getComputedStyle(card);
                    return [s.transform, s.zIndex, s.filter, s.opacity];
                });
            });
            cycle.push({paths, frames});
            const done = Promise.all(animations.map(a => a.finished));
            animations.forEach(a => a.finish());
            await done;
            if (at("front") !== ordered[1]) throw Error("Unexpected front card");
        }
        return cycle;
    }"""
    reference = {}
    for url, count in [("/", 3), ("/solutions#bereg", 5), ("/solutions#ridge", 5),
                       ("/solutions#route", 5), ("/solutions#nexus", 5)]:
        page.goto("http://testserver" + url)
        page.evaluate("document.fonts.ready")
        scope = url.removeprefix("/solutions") if "#" in url else ".hero"
        stage = page.locator(f"{scope} .showcase-stage")
        for direction in (1, -1):
            cycle = stage.evaluate(sample, direction)
            assert len(cycle) == count
            for step in cycle:
                assert step == cycle[0]
                paths = step["paths"]
                assert paths == reference.setdefault((count, direction), paths)
                # Geometry and timing match across pages, lighting differs.
                geometry = [(duration, easing, [(f["offset"], f["transform"], f["zIndex"])
                             for f in frames]) for duration, easing, frames in paths]
                assert geometry == reference.setdefault(direction, geometry)
                if count == 5:
                    assert all(frame[i][3] == "1" for frame in step["frames"] for i in (0, 1))
        if count == 5:
            stage.locator('[data-position="far-right"]').evaluate("card => card.click()")
            page.wait_for_selector(f'{scope} [data-position="front"][data-image="{scope[1:]}-3"]')
