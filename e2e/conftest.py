def pytest_configure(config):
    config.addinivalue_line("markers", "live: needs Google Cloud and a running backend with Gemini Live")
