"""The industry tags the filters offer (the owner, 28-Dec-2026: a short list let mistakes into searches).

One line per tag: name | LinkedIn industry numbers (Hunter filters by these) | the words it is searched under
where there is no industry field (Apollo, keyword search). A tag without a number is a trade LinkedIn has no
industry for: Hunter is not asked for it, the other sources search its words. Stdlib only."""
from __future__ import annotations

import difflib

_TABLE = """
Automobile|53|automobile;automotive
Auto Components|53|auto components;auto parts;automotive components
Tyre|53|tyre;tyres
Steel Manufacturing|56|steel
Die Casting|56|die casting;casting
Aerospace & MRO|52|aerospace;aviation
Defense|1|defence;defense
Electrical & Electronics|112|electrical;electronics
Warehousing & Logistics|116,93|logistics;warehousing
Mining|56|mining;mines
Pharmaceuticals|15|pharma;pharmaceuticals
Chemicals|54|chemicals;chemical
FMCG|25|FMCG;consumer goods
Food Processing|23|foods;food processing
Textiles|60|textiles;textile
Cement|49|cement
Oil & Gas|57|oil;gas;petroleum
Power & Utilities|59|power;utilities
Renewable Energy|144|solar;renewable energy
Construction|48|construction;infrastructure
Real Estate|44|realty;real estate
Packaging|146|packaging
Plastics & Polymers|117|plastics;polymers
Glass|145|glass
Paper & Pulp|61|paper;pulp
Machinery & Equipment|55|machinery;equipment
Semiconductors|7|semiconductors;semiconductor
Medical Devices|17|medical devices;medical equipment
Consumer Electronics|24|electronics
Retail|27|retail
E-commerce|6|e-commerce;ecommerce
SaaS|4|saas
IT Services|96|IT services;software services
Telecom|8|telecom;telecommunications
Banking|41|bank;banking
Insurance|42|insurance
Healthcare|14|healthcare;hospital
Education|69|education
Hospitality|31|hospitality;hotel
Shipping & Ports|95|shipping;ports
Railways|62|railways;rail
Agriculture|63|agriculture;agri
Springs||springs
Castings & Foundry||castings;foundry
Forging||forging;forgings
Fasteners||fasteners
Bearings||bearings
Pumps||pumps
Valves||valves
Gears & Gearboxes||gears;gearbox
Fabrication||fabrication;fabricators
Sheet Metal||sheet metal
Precision Machining||precision components;CNC machining
Press Tools & Dies||press tools;tool room
Electroplating & Powder Coating||electroplating;powder coating
Heat Treatment||heat treatment
Wires & Cables||cables;wires
Transformers||transformers
Switchgear & Control Panels||switchgear;control panels
Electric Motors||electric motors
HVAC & Refrigeration||HVAC;refrigeration
Boilers & Heat Exchangers||boilers;heat exchangers
Compressors||compressors
Material Handling||material handling;conveyors
Furnaces||furnaces
Pipes & Tubes||pipes;tubes
Aluminium||aluminium;aluminum
Brass & Copper||brass;copper
Stainless Steel||stainless steel
Rubber||rubber
Paints & Coatings||paints;coatings
Dyes & Pigments||dyes;pigments
Adhesives & Sealants||adhesives;sealants
Agrochemicals||agrochemicals;pesticides
Fertilisers||fertilisers;fertilizers
Ceramics & Tiles||ceramics;tiles
Sanitaryware||sanitaryware
Marble & Granite||marble;granite
Laboratory Equipment||laboratory equipment
Footwear & Leather||footwear;leather
Diamonds||diamonds
Bakery & Confectionery||bakery;confectionery
Spices||spices
Edible Oil||edible oil
Sugar||sugar
Cold Storage||cold storage
Accounting|47|accounting;chartered accountants
Airlines|94|airlines
Alternative Dispute Resolution|120|arbitration
Alternative Medicine|125|ayurveda;homeopathy
Animation|127|animation
Apparel & Fashion|19|apparel;garments
Architecture & Planning|50|architects;architecture
Arts & Crafts|111|handicrafts
Biotechnology|12|biotech;biotechnology
Broadcast Media|36|broadcasting;television
Building Materials|49|building materials
Business Supplies & Equipment|138|office supplies;stationery
Capital Markets|129|capital markets;stock broking
NGOs & Social Organisations|90,100|NGO;foundation
Philanthropy & Fund-Raising|131,101|philanthropy;fundraising
Civil Engineering|51|civil engineering;civil contractor
Commercial Real Estate|128|commercial real estate
Cybersecurity|118|cybersecurity;network security
Computer Games|109|gaming
Computer Hardware|3|computer hardware
Computer Networking|5|networking
Software|4|software
Consumer Services|91|consumer services
Cosmetics & Personal Care|18|cosmetics;personal care
Dairy|65|dairy
Design Studios|99|design studio
E-Learning|132|e-learning;edtech
Entertainment|28|entertainment
Environmental Services|86|environmental;waste management
Events & Exhibitions|110|events;exhibitions
Executive Office|76|executive office
Facility Management|122|facility management;housekeeping
Financial Services|43|financial services;finance
Fine Art|38|fine art
Fisheries|66|fisheries;seafood
Food & Beverages|34|food;beverages
Furniture|26|furniture
Gambling & Casinos|29|casino
Government|75|government
Government Relations|148|government relations
Graphic Design|140|graphic design
Health & Wellness|124|wellness;fitness
Higher Education|68|college;university
Schools|67|school
Human Resources|137|HR services;human resources
Import & Export|134|exporters;import export
Individual & Family Services|88|family services
Industrial Automation|147|automation
Information Services|84|information services
International Affairs|74|international affairs
International Trade|141|international trade;trading
Internet|6|internet
Investment Banking|45|investment banking
Investment Management|46|investment management;wealth management
Judiciary|73|judiciary
Law Enforcement|77|police
Law Firms & Legal Services|9,10|law firm;legal
Legislative Office|72|legislative
Travel & Tourism|30|travel;tourism
Libraries|85|library
Jewellery & Luxury Goods|143|jewellery;jewelry
Management Consulting|11|consulting;consultancy
Market Research|97|market research
Marketing & Advertising|80|marketing agency;advertising
Mechanical & Industrial Engineering|135|mechanical engineering;engineering works
Media Production|126|media production
Medical Practice|13|clinic
Mental Health|139|mental health
Military|71|military
Motion Pictures & Film|35|films
Museums & Institutions|37|museum
Music|115|music
Nanotechnology|114|nanotechnology
Newspapers|81|newspaper
Online Media|113|online media
Outsourcing & BPO|123|outsourcing;BPO
Courier & Freight|87|courier;freight
Performing Arts|39|performing arts
Photography|136|photography
Political Organisations|107|political
Printing|83|printing
Training & Coaching|105|training;coaching
Program Development|102|program development
Public Policy|79|public policy
Public Relations|98|public relations
Public Safety|78|public safety
Publishing|82|publishing
Ranching|64|ranching
Recreation & Clubs|40|recreation;club
Religious Institutions|89|religious
Research|70|research
Restaurants|32|restaurants
Security Services|121|security services
Shipbuilding|58|shipbuilding
Sporting Goods|20|sports goods
Sports|33|sports
Staffing & Recruiting|104|staffing;recruitment
Supermarkets|22|supermarket
Think Tanks|130|think tank
Tobacco|21|tobacco
Translation|108|translation
Transportation & Trucking|92|transport;trucking
Venture Capital & Private Equity|106|venture capital;private equity
Veterinary|16|veterinary
Wholesale & Distribution|133|wholesale;distributors
Breweries & Distilleries|142|brewery;distillery
Wireless|119|wireless
Writing & Editing|103|content writing
"""

NAMES: tuple
CODES: dict = {}
WORDS: dict = {}
for _line in _TABLE.strip().splitlines():
    _name, _codes, _words = _line.split("|")
    WORDS[_name] = tuple(_words.split(";"))
    if _codes:
        CODES[_name] = tuple(int(c) for c in _codes.split(","))
NAMES = tuple(WORDS)


def starting(text: str) -> list:
    """Tags whose name, or one of whose search words, starts with `text` (3 letters or more), names first."""
    fold = " ".join(str(text or "").split()).casefold()
    if len(fold) < 3:
        return []
    named = [n for n in NAMES if n.casefold().startswith(fold)]
    said = [n for n in NAMES if n not in named and any(w.casefold().startswith(fold) for w in WORDS[n])]
    return named + said


def close(text: str) -> list:
    """The tags a misspelling most likely meant ("pharmacutical" is Pharmaceuticals). [] when nothing is near."""
    fold = " ".join(str(text or "").split()).casefold()
    if len(fold) < 4:
        return []
    known = {}
    for name in NAMES:
        for said in (name, *WORDS[name]):
            known.setdefault(said.casefold(), name)
    return list(dict.fromkeys(known[k] for k in difflib.get_close_matches(fold, list(known), n=3, cutoff=0.8)))
