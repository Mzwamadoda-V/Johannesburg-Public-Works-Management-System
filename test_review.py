import os
import unittest
from unittest.mock import patch
from werkzeug.security import generate_password_hash

with patch.dict(os.environ, MONGO_DB="demo", NEO4J_URI="bolt://localhost", NEO4J_USER="", NEO4J_PASSWORD=""), patch("dotenv.load_dotenv"), patch("pymongo.MongoClient"), patch("neo4j.GraphDatabase.driver"):
    import main

class Review(unittest.TestCase):
    def setUp(self):
        main.app.testing = True
        self.client = main.app.test_client()
        mock = patch.object(main, "get_mysql_connection")
        self.db = mock.start()
        self.addCleanup(mock.stop)
        self.cur = self.db.return_value.cursor.return_value
        self.cur.lastrowid = 1
        self.cur.fetchone.return_value = dict(region_name="Demo", tech_id=1, tech_name="Demo",
                                              password_hash=generate_password_hash("fixture"))
    def test_public(self):
        for path in ["/","/complaints","/issues","/technician/login"]:
            self.assertEqual(self.client.get(path).status_code,200,path)
    def test_access(self):
        self.assertEqual(self.client.post("/api/update_status",json={}).status_code,401)
        self.assertEqual(self.client.post("/api/technician/delete_complaint",json={}).status_code,401)
        self.client.post("/technician/login",data=dict(tech_name="Demo",password="wrong"))
        self.assertEqual(self.client.get("/tech-dashboard").status_code,302)
    def test_login(self):
        self.client.post("/technician/login",data=dict(tech_name="Demo",password="fixture"))
        for path in ["/admin","/tech-dashboard","/mongodb","/neo4j"]:
            page = self.client.get(path)
            self.assertEqual(page.status_code,200,path)
            self.assertEqual(page.data.lower().count(b"<html"),1,path)
        self.assertEqual(self.client.post("/api/update_status",json=dict(status="unknown")).status_code,400)
    def test_submit(self):
        self.assertEqual(self.client.post("/api/submit",json={}).status_code,400)
        self.db.assert_not_called()
        response = self.client.post("/api/submit",json=dict(citizen_name="Demo",phoneNumber="000",
            issue_type="POTHOLE",region_id=1,priority="HIGH",description="Example",latitude=-26,longitude=28))
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.json["request_id"],1)
        self.assertTrue(main.inspections_collection.update_one.call_args.kwargs["upsert"])
        main.neo4j_driver.session.return_value.__enter__.return_value.run.assert_called()
