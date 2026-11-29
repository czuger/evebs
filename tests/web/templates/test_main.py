from flask import Flask, render_template


def test_renders_title(app: Flask) -> None:
    """Render title in the response."""
    with app.test_request_context('/'):
        html = render_template('index.html', title='Eve Online Business Advisor')
    assert 'Eve Online Business Advisor' in html
