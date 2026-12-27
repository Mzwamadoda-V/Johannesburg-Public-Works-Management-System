# Johannesburg Public Works Management System

I developed a web application that allows residents to report municipal infrastructure problems in Johannesburg. Technicians can sign in, view complaints and update the progress of each request.



I used a pothole as an example of how the system works. When a resident reports a pothole, the system creates a maintenance request in MySQL and returns a request number. I used MongoDB to store the complaint details in the inspections collection. With Neo4j, I linked the resident to the issue they reported and the issue to the region where it was reported.

I used Python and Flask for the backend and HTML, CSS and JavaScript for the interface. I used vis-network to display the relationships in Neo4j. The MySQL tables are citizen, regions, issues, maintenance_requests and technicians.

Technicians can sign in and update the status of a request in MySQL. One improvement I would make is to allow residents to check their own requests using the request number. I would also make sure that changes made in one database are reflected in the other databases where applicable.
