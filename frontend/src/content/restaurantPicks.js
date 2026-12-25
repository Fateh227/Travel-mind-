const restaurantGuides = {
  jaipur: "https://welcometojaipur.in/food-where-to-eat",
  delhi: "https://www.eater.com/maps/best-restaurants-new-delhi-india",
  agra: "https://www.district.in/blog/where-to-eat-agra",
  goa: "https://lbb.in/goa/must-visit-restaurants-in-goa/",
  manali: "https://www.tripadvisor.com/Restaurants-g297618-Manali_Kullu_District_Himachal_Pradesh.html",
  udaipur: "https://www.incredibleindia.gov.in/en/rajasthan/udaipur/savoring-rajasthani-delights",
  varanasi: "https://www.incredibleindia.gov.in/en/uttar-pradesh/varanasi/culinary-delights-of-varanasi",
};

const lists = {
  Jaipur: [
    ["Laxmi Misthan Bhandar", "Rajasthani meals and sweets", "Johari Bazaar"],
    ["Rawat Misthan Bhandar", "Pyaaz kachori and local snacks", "Station Road"],
    ["Niros", "Indian, Mughlai and continental dishes", "MI Road"],
    ["Handi Restaurant", "Rajasthani and Mughlai dishes", "MI Road"],
    ["Natraj Restaurant", "Vegetarian Rajasthani thali", "MI Road · Panch Batti"],
    ["Spice Court", "Rajasthani curries and regional dishes", "Civil Lines"],
  ],
  Delhi: [
    ["Al Jawahar", "Old Delhi Mughlai classics", "Near Jama Masjid"],
    ["Gulati Restaurant", "Punjabi dishes and vegetarian options", "Pandara Market"],
    ["Indian Accent", "Contemporary Indian cuisine", "Lodhi Road"],
    ["Lha Kitchen", "Nepalese momos and thalis", "Humayunpur"],
    ["Greenr Cafe", "Vegan meals and desserts", "Greater Kailash I"],
    ["Little Saigon", "Vietnamese dishes", "Hauz Khas"],
  ],
  Agra: [
    ["Joney's Place", "North Indian and casual meals", "Tajganj · South Gate area"],
    ["Pinch of Spice", "North Indian and Mughlai dishes", "Fatehabad Road"],
    ["Mama Chicken Mama Franky House", "Casual North Indian and street-food style dishes", "Sadar Bazaar"],
    ["Deviram Sweets and Restaurant", "Sweets and local breakfast dishes", "Rakabganj"],
    ["Dasaprakash", "South Indian vegetarian dishes", "Fatehabad Road"],
    ["Infini – The Sky Lounge", "North Indian dining", "Tajganj"],
  ],
  Goa: [
    ["Gunpowder", "South Indian and coastal dishes", "Assagao"],
    ["Vinayak Family Restaurant", "Goan thali and local seafood", "Assagao"],
    ["Ritz Classic", "Goan fish thali and local dishes", "Panjim"],
    ["Martin's Corner", "Goan and seafood dishes", "Betalbatim"],
    ["Mum's Kitchen", "Goan home-style cuisine", "Panjim"],
    ["Pousada By The Beach", "Goan and coastal dishes", "Calangute"],
  ],
  Manali: [
    ["Basho Restaurant", "Italian and Indian dishes", "Manali"],
    ["The Pahadi", "Indian and Chinese dishes", "Manali"],
    ["Southern Souls Cafe", "Vegetarian Indian and café dishes", "Manali"],
    ["Cafe 1947", "International café dishes", "Old Manali · Beas riverside"],
    ["The Johnson's Cafe", "Italian and Indian dishes", "Manali"],
    ["Chopsticks", "Chinese dishes", "Manali"],
  ],
  Udaipur: [
    ["Upre by 1559 AD", "Modern Rajasthani dishes", "Near Jagdish Temple"],
    ["Natraj Dining Hall", "Rajasthani and Gujarati thali", "Central Udaipur"],
    ["Millets of Mewar", "Health-conscious meals and Mewari dishes", "Udaipur"],
    ["Jagat Niwas Palace Restaurant", "Indian and Rajasthani dishes", "Lake Pichola"],
    ["Ambrai at Amet Haveli", "Rajasthani and continental dishes", "Lake Pichola"],
    ["Khamma Ghani", "Rajasthani, North Indian and tandoori dishes", "Rang Sagar"],
  ],
  Varanasi: [
    ["Kashi Chaat Bhandar", "Banarasi chaat", "Godowlia"],
    ["Shree Ram Bhandar", "Kachori and local breakfast", "Thatheri Bazaar"],
    ["Baati Chokha", "Regional baati chokha dishes", "Varanasi"],
    ["Pahalwan Lassi", "Local lassi", "Varanasi"],
    ["Potli", "Baati chokha and regional dishes", "Varanasi"],
    ["Deena Chaat Bhandar", "Local chaat", "Varanasi"],
  ],
};

const normalizedLists = Object.fromEntries(
  Object.entries(lists).map(([city, places]) => [
    city.toLocaleLowerCase("en-IN"),
    places.map(([name, cuisine, area], index) => ({
      id: `${city.toLocaleLowerCase("en-IN")}-${index}`,
      name,
      cuisine,
      area,
      sourceUrl: restaurantGuides[city.toLocaleLowerCase("en-IN")],
      checkedAt: "2026-12",
    })),
  ]),
);

export function restaurantPicksForDay(destination, dayNumber) {
  const places = normalizedLists[String(destination || "").trim().toLocaleLowerCase("en-IN")];
  if (!places?.length) return [];
  const offset = Math.max(0, (Number(dayNumber) - 1) * 2) % places.length;
  return [places[offset], places[(offset + 1) % places.length]];
}
