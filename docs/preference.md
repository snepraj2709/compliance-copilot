# Code Implementation preference

 keep the changes minimal and to the point 

 keep the documentation texts crisp and free of jargon and complex words 
 
 make sure every task is implemented using least code without over engineering and adding unnecessary complexity

 keep the stack limited to what's already approved in technical-architecture.md 

 Keep the folders and files structured,
 
 Every functionality and feature should get its own folder eg- the data, evals, analysis, retrieval are individual modules and files related to that feature or module should go in that respective folder and a common folder should have the files and function that's reused across one of more modules

 Use DRY principle for code, data types, schema, and components. Don't write functions, types, components for one off use cases, make sure if needed anywhere else in the project they can be referenced easily, eg- common button, card, table, filter component etc

 use humanizer skill to generate any text, human readable data, .md files and docs
