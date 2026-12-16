Build the product table in index.html (plain HTML, CSS and JavaScript in this repository, no libraries, no build step;
it must work when index.html is opened straight from disk). The products are in data.js as window.PRODUCTS.

- A table with the columns "Name", "Price" and "Stock", one row per product, in the order of data.js. Price is shown
  in euros with two decimals and a euro sign before it (320 shows as "€3.20"). A product with stock 0 shows
  "Out of stock" in the Stock column.
- Each column header is a button. Pressing it sorts by that column ascending; pressing the same header again sorts
  descending. Names sort without letter case (bananas comes after Apples). Equal prices keep their data.js order. The
  sorted column's header cell has aria-sort="ascending" or "descending"; the other header cells have none.
- A search box labelled "Search" above the table shows only the rows whose name contains the typed text, without
  letter case. The current sort is kept. When no row matches, the table body shows a single row "No products found".
