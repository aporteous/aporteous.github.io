// Renders page content client-side, like a typical SPA. Raw HTML has an empty #app.
(function () {
  var page = document.body.getAttribute("data-page");
  var nav = '<nav>' +
    '<a href="/en-gb/">Home</a> <a href="/en-gb/bikes/city-e1/">City E1</a> ' +
    '<a href="/en-gb/bikes/trail-x/">Trail X</a> <a href="/en-gb/pricing/">Prices and finance</a> ' +
    '<a href="/en-gb/delivery/">Delivery</a> <a href="/en-gb/returns/">Returns</a> ' +
    '<a href="/en-gb/about/">About us</a> <a href="/fr-fr/">Français</a></nav>';
  var pages = {
    home: {
      h1: "Brightside Bikes — electric bikes delivered across the UK",
      body: "<p>Brightside designs lightweight electric bikes for city commuters. Every bike comes " +
        "with a two-year warranty and free home setup. Our City E1 costs £1,899 and the Trail X " +
        "costs £2,499. Spread the cost with 0% finance over 24 months. Thousands of riders have " +
        "switched their commute to Brightside, cutting travel costs and arriving fresh. Test rides " +
        "are available at partner shops in London, Bristol and Manchester, and every order " +
        "includes a fitting call with one of our mechanics so the bike is set up for you. " +
        "Batteries are removable and charge from a normal socket in four hours.</p>",
      ld: { "@context": "https://schema.org", "@type": "Product", "name": "City E1",
            "offers": { "@type": "Offer", "price": "1899.00", "priceCurrency": "GBP" } }
    },
    city: {
      h1: "City E1",
      body: "<p>The City E1 weighs 16kg, has a 70km range and costs £1,899. Rated 4.6 by riders.</p>",
      ld: { "@context": "https://schema.org", "@type": "Product", "name": "City E1",
            "offers": { "@type": "Offer", "price": "1899.00", "priceCurrency": "GBP" },
            "aggregateRating": { "@type": "AggregateRating", "ratingValue": "4.6", "reviewCount": "120" } }
    },
    trail: { h1: "Trail X", body: "<p>The Trail X is our off-road e-bike, £2,499.</p>" },
    pricing: { h1: "Prices and finance", body: "<p>City E1 £1,899. Trail X £2,499. 0% finance over 24 months.</p>" },
    about: { h1: "About Brightside", body: "<p>Founded in Bristol in 2019 to get more people cycling.</p>" },
    fr: { h1: "Brightside — vélos électriques", body: "<p>Livraison en France métropolitaine.</p>" }
  };
  var p = pages[page];
  if (!p) return;
  document.getElementById("app").innerHTML = nav + "<main><h1>" + p.h1 + "</h1>" + p.body + "</main>";
  if (p.ld) {
    var s = document.createElement("script");
    s.type = "application/ld+json";
    s.textContent = JSON.stringify(p.ld);
    document.head.appendChild(s);
  }
})();
