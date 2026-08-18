import random

class BluetoothMock:
    def discover_nearby_devices(self, max_devices=5):
        """
        Simulate discovering nearby devices via Bluetooth/WiFi.
        Returns a list of fake device names.
        """
        device_pool = [
            "PahadLink_User_A",
            "PahadLink_User_B",
            "PahadLink_User_C",
            "PahadLink_User_D",
            "PahadLink_User_E",
            "PahadLink_User_F",
            "PahadLink_User_G",
        ]
        num = random.randint(0, max_devices)
        return random.sample(device_pool, num)
    